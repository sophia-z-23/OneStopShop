"""Database helpers for offers. A customer offers a price for an item
and the business that posted it can accept or decline"""

import cs304dbi as dbi


def make_offer(conn, customer_id, post_id, price, message):
    """Add a pending offer; does not committ"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''insert into offer (customer_id, post_id, price, message)
                        values (%s, %s, %s, %s)''',
                     [customer_id, post_id, price, message])


def get_offer(conn, offer_id):
    """Return one offer with its posting's owner and title, or None"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select offer.offer_id, offer.post_id, offer.status,
                               offer.price, posting.account_id as business_id,
                               posting.title
                        from offer
                        join posting on offer.post_id = posting.post_id
                        where offer.offer_id = %s''',
                     [offer_id])
        return curs.fetchone()


def set_offer_status(conn, offer_id, status):
    """Set an offer to 'accepted' or 'declined'. Does not commit."""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''update offer set status = %s where offer_id = %s''',
                     [status, offer_id])


def decline_other_offers(conn, post_id, accepted_offer_id):
    """After one offer on an item is accepted, decline the item's other
    pending offers; does not commit."""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''update offer set status = 'declined'
                        where post_id = %s and offer_id != %s
                          and status = 'pending' ''',
                     [post_id, accepted_offer_id])


def get_offers_for_business(conn, business_id):
    """Return every offer on this business's postings: pending ones first,
    then the rest, sorted by time"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select offer.offer_id, offer.price, offer.message,
                               offer.status, offer.created_at,
                               posting.post_id, posting.title,
                               account.account_id, account.username
                        from offer
                        join posting on offer.post_id = posting.post_id
                        join account on offer.customer_id = account.account_id
                        where posting.account_id = %s
                        order by case when offer.status = 'pending' then 0 else 1 end,
                                 offer.created_at desc, offer.offer_id desc''',
                     [business_id])
        return curs.fetchall()


def get_offers_for_post(conn, post_id):
    """Return the offers on one posting, pending first, with the offering customer.
     Only visible for the posting's owner"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select offer.offer_id, offer.price, offer.message,
                               offer.status, offer.created_at,
                               account.account_id, account.username
                        from offer
                        join account on offer.customer_id = account.account_id
                        where offer.post_id = %s
                        order by case when offer.status = 'pending' then 0 else 1 end,
                                 offer.created_at desc, offer.offer_id desc''',
                     [post_id])
        return curs.fetchall()


def get_customer_offers_for_post(conn, customer_id, post_id):
    """Return one customer's own offers on one posting, newest first"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select offer_id, price, message, status, created_at
                        from offer
                        where customer_id = %s and post_id = %s
                        order by created_at desc, offer_id desc''',
                     [customer_id, post_id])
        return curs.fetchall()


def get_offers_by_customer(conn, customer_id):
    """Return all of one customer's offers, with the item and business,
    newest first (for the customer's dashboard)"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select offer.offer_id, offer.price, offer.status,
                               offer.created_at, posting.post_id, posting.title,
                               business.business_name
                        from offer
                        join posting on offer.post_id = posting.post_id
                        join business on posting.account_id = business.account_id
                        where offer.customer_id = %s
                        order by offer.created_at desc, offer.offer_id desc''',
                     [customer_id])
        return curs.fetchall()


def get_offers_with_business(conn, customer_id, business_id):
    """Return the offers one customer has made on one business's postings,
    newest first (for the customer profile a business sees)"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select offer.price, offer.message, offer.status,
                               offer.created_at, posting.post_id, posting.title
                        from offer
                        join posting on offer.post_id = posting.post_id
                        where offer.customer_id = %s and posting.account_id = %s
                        order by offer.created_at desc, offer.offer_id desc''',
                     [customer_id, business_id])
        return curs.fetchall()