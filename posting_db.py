"""Database helpers for business postings (items and scheduling)"""

import cs304dbi as dbi
from flask import (session, flash, redirect, url_for, request)


def is_business(conn, account_id):
    """Return True if this account has a row in the business table"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select account_id from business where account_id = %s''',
                     [account_id])
        return curs.fetchone() is not None


def insert_posting(conn, account_id, post_type, title, price, description):
    """Insert a posting with no image yet and return its new post_id
    Does not commit; the caller commits after the image is saved"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''insert into posting
                            (account_id, post_type, title, price, description,
                             created_at)
                        values (%s, %s, %s, %s, %s, now())''',
                     [account_id, post_type, title, price, description])
        return curs.lastrowid


def set_image(conn, post_id, filename):
    """Record the saved image's filename for a posting"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''update posting set image_link = %s where post_id = %s''',
                     [filename, post_id])


def insert_time_slot(conn, post_id, start_time, end_time):
    """Add one open (unbooked) time slot to a scheduling posting.
    customer_id stays NULL until a customer books the slot"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''insert into time_slot
                            (post_id, start_time, end_time, customer_id)
                        values (%s, %s, %s, NULL)''',
                     [post_id, start_time, end_time])


def get_posting(conn, post_id):
    """Return one posting as a dict or None"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select post_id, account_id, post_type, title, price,
                               description, image_link, created_at
                        from posting
                        where post_id = %s''',
                     [post_id])
        return curs.fetchone()


def get_postings_by_account(conn, account_id):
    """Return all postings made by one account, newest first"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select post_id, post_type, title, price, image_link,
                               created_at,
                               (select count(*) from likes
                                where likes.post_id = posting.post_id)
                                   as like_count,
                               (select count(*) from comments
                                where comments.post_id = posting.post_id)
                                   as comment_count
                        from posting
                        where account_id = %s
                        order by created_at desc, post_id desc''',
                     [account_id])
        return curs.fetchall()

def count_followers(conn, business_id):
    """Return how many customers follow this business"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select count(*) as n from following where bid = %s''',
                     [business_id])
        return curs.fetchone()['n']


def count_likes(conn, post_id):
    """Return how many customers liked this posting"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select count(*) as n from likes where post_id = %s''',
                     [post_id])
        return curs.fetchone()['n']


def get_comments(conn, post_id):
    """Return a posting's comments with each customer's username and the
    business's reply (None if it hasn't replied)"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select comments.uid, account.username,
                               comments.comment, comments.reply
                        from comments
                        join account on comments.uid = account.account_id
                        where comments.post_id = %s
                        order by account.username''',
                     [post_id])
        return curs.fetchall()


def comment_exists(conn, post_id, uid):
    """True if this customer has a comment on this posting"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select uid from comments
                        where post_id = %s and uid = %s''',
                     [post_id, uid])
        return curs.fetchone() is not None


def set_reply(conn, post_id, uid, reply):
    """Save (or replace) the business's reply to one customer's comment, 
    reply=None means removal, committed in caller"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''update comments set reply = %s
                        where post_id = %s and uid = %s''',
                     [reply, post_id, uid])

def get_time_slots(conn, post_id):
    """Return the time slots for a posting"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select slot_id, start_time, end_time, customer_id
                        from time_slot
                        where post_id = %s
                        order by start_time''',
                     [post_id])
        return curs.fetchall()

def like_post(post_id):
    uid = session.get('account_id')
    with dbi.connect() as conn:
        with dbi.dict_cursor(conn) as curs:
            curs.execute('''select * from likes where post_id = %s and uid = %s limit 1''', (post_id, uid))
            existing = curs.fetchone()
            if existing:
                curs.execute('''delete from likes where post_id = %s and uid = %s''', (post_id, uid))
                flash('Like removed.')
            else:
                curs.execute('''insert into likes (post_id, uid) values (%s, %s)''', (post_id, uid))
                flash('Like added.')
            conn.commit()
    return redirect(url_for('customer_dashboard', account_id=uid, ))

def comment_post(post_id):
    uid = session.get('account_id')
    if uid is None:
        flash('Please log in to comment.')
        return redirect(url_for('login'))

    comment = (request.form.get('comment') or '').strip()
    if not comment:
        flash('Please enter a comment.')
        return redirect(url_for('customer_dashboard', account_id=uid))

    with dbi.connect() as conn:
        with dbi.dict_cursor(conn) as curs:
            try:
                curs.execute('''insert into comments (post_id, uid, comment) values (%s, %s, %s)''', (post_id, uid, comment))
                flash('Comment added.')
            except IntegrityError:
                flash('You have already commented on this post.')
            conn.commit()
    return redirect(url_for('customer_dashboard', account_id=uid))

def delete_comment(post_id):
    uid = session.get('account_id')
    if uid is None:
        flash('Please log in to delete comments.')
        return redirect(url_for('login'))

    with dbi.connect() as conn:
        with dbi.dict_cursor(conn) as curs:
            curs.execute('''delete from comments where post_id = %s and uid = %s''', (post_id, uid))
            conn.commit()
            
    flash('Comment deleted.')
    return redirect(url_for('customer_dashboard', account_id=uid))

def book_slot(slot_id):
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in to book slots.')
        return redirect(url_for('login'))

    with dbi.connect() as conn:
        with dbi.dict_cursor(conn) as curs:
            rows = curs.execute('''update time_slot 
            set customer_id = %s 
            where slot_id = %s and customer_id is null''', (account_id, slot_id))
            conn.commit()
    if rows == 0:
        flash('Slot is already booked or does not exist.')
    else:
        flash('Time slot booked successfully.')

    return redirect(url_for('customer_dashboard', account_id=account_id))

def unbook_slot(slot_id):
    """Cancel a booking for a time slot. Only the customer who booked it can unbook it."""
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in to unbook slots.')
        return redirect(url_for('login'))

    with dbi.connect() as conn:
        with dbi.dict_cursor(conn) as curs:
            rows = curs.execute('''update time_slot 
            set customer_id = NULL 
            where slot_id = %s and customer_id = %s''', (slot_id, account_id))
            conn.commit()
    if rows == 0:
        flash('You have not booked this slot or it does not exist.')
    else:
        flash('Time slot unbooked successfully.')

    return redirect(url_for('customer_dashboard', account_id=account_id))
