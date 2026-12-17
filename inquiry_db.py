"""Queries for inquiries, which are private questions a customer sends a business
about one posting. Unlike comments, only the business (and the customer
who sent it) can see an inquiry, and the business can reply to it"""

import cs304dbi as dbi


def make_inquiry(conn, customer_id, post_id, message):
    """Saves a new inquiry from customer_id about post_id"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''insert into inquiry (customer_id, post_id, message)
                        values (%s, %s, %s)''',
                     [customer_id, post_id, message])


def get_inquiry(conn, inquiry_id):
    """Returns the inquiry with the id of the business that owns its
    posting (business_id), or None if there is no such inquiry"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select inquiry.inquiry_id, inquiry.post_id,
                               posting.account_id as business_id
                        from inquiry
                        join posting on inquiry.post_id = posting.post_id
                        where inquiry.inquiry_id = %s''',
                     [inquiry_id])
        return curs.fetchone()


def set_reply(conn, inquiry_id, reply):
    """Sets (or with None, removes) the business's reply to an inquiry"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''update inquiry set reply = %s
                        where inquiry_id = %s''',
                     [reply, inquiry_id])


def get_inquiries_for_post(conn, post_id):
    """Returns every inquiry on a posting with the sender's username,
    newest first (for the business that owns the posting)"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select inquiry.inquiry_id, inquiry.message,
                               inquiry.reply, inquiry.created_at,
                               account.account_id, account.username
                        from inquiry
                        join account on inquiry.customer_id = account.account_id
                        where inquiry.post_id = %s
                        order by inquiry.created_at desc, inquiry.inquiry_id desc''',
                     [post_id])
        return curs.fetchall()


def get_customer_inquiries_for_post(conn, customer_id, post_id):
    """Returns one customer's own inquiries on a posting, newest first"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select inquiry_id, message, reply, created_at
                        from inquiry
                        where customer_id = %s and post_id = %s
                        order by created_at desc, inquiry_id desc''',
                     [customer_id, post_id])
        return curs.fetchall()

def get_inquiries_by_customer(conn, customer_id):
    """Returns all of one customer's inquiries, with the posting title and
    business name, newest first (for the customer's dashboard)"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select inquiry.inquiry_id, inquiry.post_id,
                               inquiry.message, inquiry.reply,
                               inquiry.created_at, posting.title,
                               business.business_name
                        from inquiry
                        join posting on inquiry.post_id = posting.post_id
                        join business on posting.account_id = business.account_id
                        where inquiry.customer_id = %s
                        order by inquiry.created_at desc, inquiry.inquiry_id desc''',
                     [customer_id])
        return curs.fetchall()