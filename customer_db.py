"""Database helpers for what businesses can see about customers"""

import cs304dbi as dbi
import posting_db
from pymysql.err import IntegrityError


def get_customer(conn, account_id):
    """Return a customer's username, email and contact info, or None if
    this account isn't a customer"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select account.account_id, account.username,
                               account.email, customers.contact_info
                        from account
                        join customers on account.account_id = customers.account_id
                        where account.account_id = %s''',
                     [account_id])
        return curs.fetchone()


def get_bookings_with_business(conn, customer_id, business_id):
    """Return the time slots this customer has booked on this
    business's postings, closet to current time first"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select posting.post_id, posting.title,
                               time_slot.start_time, time_slot.end_time
                        from time_slot
                        join posting on time_slot.post_id = posting.post_id
                        where time_slot.customer_id = %s
                          and posting.account_id = %s
                        order by time_slot.start_time''',
                     [customer_id, business_id])
        return curs.fetchall()
  
def search_business_name(conn, query):
  """Return a list of businesses whose business_name matches query"""
  with dbi.dict_cursor(conn) as curs:
        curs.execute('''select business_name, account_id from business where business_name like %s''', ('%' + query + '%',))
        return curs.fetchall()

def search_business_tags(conn, query):
  """Return a list of businesses whose tags match query"""
  with dbi.dict_cursor(conn) as curs:
        curs.execute('''select distinct business.business_name, business.account_id
                        from business
                        join business_tag on business.account_id = business_tag.bid
                        join tag on business_tag.tag_id = tag.tag_id
                        where tag.name like %s''', ('%' + query + '%',))
        return curs.fetchall()

def search_post_tags(conn, query):
  """Return a list of postings whose tags match query"""
  with dbi.dict_cursor(conn) as curs:
        curs.execute('''select posting.post_id, posting.title, posting.account_id, posting.post_type, posting.price, posting.image_link, posting.created_at,
                               business.business_name
                        from posting
                        join business on posting.account_id = business.account_id
                        join post_tag on posting.post_id = post_tag.post_id
                        join tag on post_tag.tag_id = tag.tag_id
                        where tag.name like %s and posting.status = 'active'
                        order by posting.created_at desc''', ('%' + query + '%',))
        return curs.fetchall()
  
def get_business_profile(conn, account_id):
  """Return the profile information for a business"""
  with dbi.dict_cursor(conn) as curs:
        curs.execute('''select contact_info, description, business_name from business where account_id = %s''', (account_id,))
        return curs.fetchone()


def update_business_profile(conn, account_id, contact_info, description):
    """Change a business's contact email and description; does not commit."""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''update business set contact_info = %s, description = %s
                        where account_id = %s''',
                     [contact_info, description, account_id])


def get_customers_of_business(conn, business_id):
    """Return the customers who booked one of this business's time slots
    or made an offer on one of its items (with the count of each) sorted
    alphabetically"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select account.account_id, account.username, account.email,
                               (select count(*) from time_slot
                                join posting on time_slot.post_id = posting.post_id
                                where time_slot.customer_id = account.account_id
                                  and posting.account_id = %s) as bookings,
                               (select count(*) from offer
                                join posting on offer.post_id = posting.post_id
                                where offer.customer_id = account.account_id
                                  and posting.account_id = %s) as offers
                        from account
                        join customers on account.account_id = customers.account_id
                        where account.account_id in
                              (select time_slot.customer_id from time_slot
                               join posting on time_slot.post_id = posting.post_id
                               where posting.account_id = %s)
                           or account.account_id in
                              (select offer.customer_id from offer
                               join posting on offer.post_id = posting.post_id
                               where posting.account_id = %s)
                        order by account.username''',
                     [business_id, business_id, business_id, business_id])
        return curs.fetchall()

def follow_business(conn, customer_id, business_id):
    """Insert a follow relationship between a customer and a business.
    Returns True if the follow was successful, False otherwise."""
    with dbi.dict_cursor(conn) as curs:
        try:
            curs.execute('''insert into following (cid, bid) values (%s, %s)''', (customer_id, business_id))
            conn.commit()
            return True
        except IntegrityError:
          conn.rollback()
          return False

def unfollow_business(conn, customer_id, business_id):
  """Remove the follow relationship between a customer and a business."""
  with dbi.dict_cursor(conn) as curs:
    rows = curs.execute('''delete from following where cid = %s and bid = %s''', (customer_id, business_id))
    conn.commit()
    return rows > 0
  
def get_followed_businesses(conn, customer_id):
  """Return a list of businesses followed by a customer."""
  with dbi.dict_cursor(conn) as curs:
        curs.execute('''select b.business_name, b.account_id from business b join following f on b.account_id = f.bid where f.cid = %s''', (customer_id,))
        businesses = curs.fetchall()
  return businesses

def get_followed_postings(conn, customer_id, limit=50):
  """Return a list of postings from businesses followed by a customer.
  limit: maximum number of postings to return."""
  with dbi.dict_cursor(conn) as curs:
        curs.execute('''select p.post_id, p.account_id, p.post_type, p.image_link, p.created_at,
                p.title, p.description, p.price, 
                b.business_name as business_name,
                count(l.post_id) as like_count
                from posting p
                inner join following f on p.account_id = f.bid
                inner join business b on p.account_id = b.account_id
                left join likes l on p.post_id = l.post_id
                where f.cid = %s and p.status = 'active'
                group by p.post_id, b.business_name
                order by p.created_at desc, p.post_id desc
                limit %s''', (customer_id, limit))
        postings = curs.fetchall()
  return postings

def get_postings(conn, customer_id, limit=50):
  """Return a list of postings from all businesses.
  limit: maximum number of postings to return."""
  with dbi.dict_cursor(conn) as curs:
        curs.execute('''select p.post_id, p.account_id, p.post_type, p.image_link, p.created_at,
                p.title, p.description, p.price, 
                b.business_name as business_name,
                count(l.post_id) as like_count
                from posting p
                inner join business b on p.account_id = b.account_id
                left join likes l on p.post_id = l.post_id
                where p.status = 'active'
                group by p.post_id, b.business_name
                order by p.created_at desc, p.post_id desc
                limit %s''', (limit,))
        postings = curs.fetchall()
  return postings


def update_customer_email(conn, account_id, email):
  """Change the email a customer registered with; does not commit"""
  with dbi.dict_cursor(conn) as curs:
        curs.execute('''update account set email = %s
                        where account_id = %s
                          and account_type = 'customer' ''',
                     [email, account_id])