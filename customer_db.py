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


def get_inquiries_with_business(conn, customer_id, business_id):
    """Return the inquiries this customer has sent about this
    business's postings newest first"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select posting.post_id, posting.title,
                               inquiry.message, inquiry.created_at
                        from inquiry
                        join posting on inquiry.post_id = posting.post_id
                        where inquiry.customer_id = %s
                          and posting.account_id = %s
                        order by inquiry.created_at desc''',
                     [customer_id, business_id])
        return curs.fetchall()
  
def search_businesses(conn, query):
  """Return a list of businesses whose business_name matches query"""
  with dbi.dict_cursor(conn) as curs:
        curs.execute('''select business_name, account_id from business where business_name like %s''', ('%' + query + '%',))
        return curs.fetchall()
  
def get_business_profile(conn, account_id):
  """Return the profile information for a business"""
  with dbi.dict_cursor(conn) as curs:
        curs.execute('''select contact_info, description, business_name from business where account_id = %s''', (account_id,))
        return curs.fetchone()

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
                where f.cid = %s
                group by p.post_id, b.business_name
                order by p.created_at desc, p.post_id desc
                limit %s''', (customer_id, limit))
        postings = curs.fetchall()
  return postings