"""Database helpers for tags on businesses and on postings."""

import cs304dbi as dbi


def get_business_tags(conn, business_id):
    """Return the names of a business's tags, alphabetically"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select tag.name
                        from business_tag
                        join tag on business_tag.tag_id = tag.tag_id
                        where business_tag.bid = %s
                        order by tag.name''',
                     [business_id])
        return [row['name'] for row in curs.fetchall()]


def get_post_tags(conn, post_id):
    """Return the names of a posting's tags, alphabetically"""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select tag.name
                        from post_tag
                        join tag on post_tag.tag_id = tag.tag_id
                        where post_tag.post_id = %s
                        order by tag.name''',
                     [post_id])
        return [row['name'] for row in curs.fetchall()]


def get_or_create_tag(conn, name):
    """Return the tag_id for this tag name, adding it to the tag table
    if it is new. Does not commit."""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select tag_id from tag where name = %s''', [name])
        row = curs.fetchone()
        if row is not None:
            return row['tag_id']
        curs.execute('''insert into tag (name) values (%s)''', [name])
        return curs.lastrowid


def add_business_tag(conn, business_id, name):
    """Tag a business. Adding a tag it already has does nothing.
    Does not commit."""
    tag_id = get_or_create_tag(conn, name)
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select tag_id from business_tag
                        where bid = %s and tag_id = %s''',
                     [business_id, tag_id])
        if curs.fetchone() is None:
            curs.execute('''insert into business_tag (bid, tag_id)
                            values (%s, %s)''',
                         [business_id, tag_id])


def add_post_tag(conn, post_id, name):
    """Tag a posting. Adding a tag it already has does nothing.
    Does not commit."""
    tag_id = get_or_create_tag(conn, name)
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''select tag_id from post_tag
                        where post_id = %s and tag_id = %s''',
                     [post_id, tag_id])
        if curs.fetchone() is None:
            curs.execute('''insert into post_tag (post_id, tag_id)
                            values (%s, %s)''',
                         [post_id, tag_id])


def remove_business_tag(conn, business_id, name):
    """Remove a tag from a business. Does not commit."""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''delete from business_tag
                        where bid = %s
                          and tag_id = (select tag_id from tag where name = %s)''',
                     [business_id, name])


def remove_post_tag(conn, post_id, name):
    """Remove a tag from a posting. Does not commit."""
    with dbi.dict_cursor(conn) as curs:
        curs.execute('''delete from post_tag
                        where post_id = %s
                          and tag_id = (select tag_id from tag where name = %s)''',
                     [post_id, name])