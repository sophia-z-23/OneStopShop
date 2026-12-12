"""
Author: Aldyn Borello, Sophia Zhang
"""
from flask import (Flask, render_template, make_response, url_for, request,
                   redirect, flash, session, send_from_directory, jsonify)
from pymysql.err import IntegrityError
from werkzeug.utils import secure_filename
app = Flask(__name__)

import os
import secrets
import pymysql
import magic
import cs304dbi as dbi
import posting_db
import auth_db
import customer_db

# we need a secret_key to use flash() and sessions
app.secret_key = secrets.token_hex()
app.config['UPLOADS'] = os.path.join(app.root_path, 'uploads')

# configure DBI
print(dbi.conf('szab304_db'))

# This gets us better error messages for certain common request errors
app.config['TRAP_BAD_REQUEST_ERRORS'] = True

# Uploaded images go in this folder; reject files over 2 MB
app.config['UPLOADS'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 2 * 1024 * 1024

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
ALLOWED_MIME_TYPES = {'image/png': 'png', 'image/jpeg': 'jpg',
                      'image/gif': 'gif'}

def allowed_file(filename):
    """True if the filename has an extension on the allowed list."""
    return ('.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS)

@app.route('/')
def index():
    return render_template('main.html', page_title='Main Page')


@app.route('/about/')
def about():
    return render_template('about.html', page_title='About Us')


@app.route('/join/', methods=['GET', 'POST'])
def join():
    """Create a business or customer account and log it in."""
    if request.method == 'GET':
        return render_template('join.html', page_title='Join')
    username = request.form.get('username', '').strip()
    email = request.form.get('email', '').strip() or None
    passwd1 = request.form.get('password1', '')
    passwd2 = request.form.get('password2', '')
    account_type = request.form.get('account_type')
    business_name = request.form.get('business_name', '').strip() or None
    if username == '':
        flash('username is required')
        return render_template('join.html', page_title='Join')
    if passwd1 == '':
        flash('password is required')
        return render_template('join.html', page_title='Join')
    if passwd1 != passwd2:
        flash('passwords do not match')
        return render_template('join.html', page_title='Join')
    if account_type not in ('business', 'customer'):
        flash('choose business or customer')
        return render_template('join.html', page_title='Join')
    if account_type == 'business' and business_name is None:
        flash('businesses need a business name')
        return render_template('join.html', page_title='Join')
    hashed = auth_db.hash_password(passwd1)
    with dbi.connect() as conn:
        try:
            account_id = auth_db.create_account(conn, username, email, hashed,
                                                account_type, business_name)
        except pymysql.IntegrityError:
            conn.rollback()   # end transaction
            flash('That username is taken')
            return render_template('join.html', page_title='Join')
    session['account_id'] = account_id
    session['username'] = username
    session['account_type'] = account_type
    session['logged_in'] = True
    flash(f'Welcome, {username}!')
    if account_type == 'business':
        return redirect(url_for('new_post'))
    return redirect(url_for('index'))


@app.route('/login/', methods=['GET', 'POST'])
def login():
    """Check username and password, remembers the account in the
    session"""
    if request.method == 'GET':
        return render_template('login.html', page_title='Log In')
    username = request.form.get('username', '').strip()
    passwd = request.form.get('password', '')
    with dbi.connect() as conn:
        row = auth_db.get_login_info(conn, username)
        if row is None:
            # Same message as a wrong password
            flash('login incorrect. Try again or join')
            return render_template('login.html', page_title='Log In')
        okay, new_hash = auth_db.verify_password(passwd, row['password_hash'])
        if not okay:
            flash('login incorrect. Try again or join')
            return render_template('login.html', page_title='Log In')
        if new_hash is not None:
            auth_db.update_hash(conn, row['account_id'], new_hash)
    session['account_id'] = row['account_id']
    session['username'] = username
    session['account_type'] = row['account_type']
    session['logged_in'] = True
    flash('successfully logged in as ' + username)
    if row['account_type'] == 'business':
        return redirect(url_for('new_post'))
    return redirect(url_for('index'))


# log in as any account without a password for testing
# Delete this route later 
@app.route('/test-login/<int:account_id>')
def test_login(account_id):
    with dbi.connect() as conn:
        row = auth_db.get_account(conn, account_id)
    if row is None:
        flash(f'No account with id {account_id}')
        return redirect(url_for('index'))
    session['account_id'] = row['account_id']
    session['username'] = row['username']
    session['account_type'] = row['account_type']
    session['logged_in'] = True
    flash('TEST LOGIN as {} ({})'.format(row['username'], row['account_type']))
    if row['account_type'] == 'business':
        return redirect(url_for('new_post'))
    return redirect(url_for('index'))


@app.route('/logout/', methods=['POST'])
def logout():
    if 'account_id' in session:
        session.clear()
        flash('You are logged out')
    else:
        flash('you are not logged in. Please log in or join')
    return redirect(url_for('index'))


@app.route('/post/new/', methods=['GET', 'POST'])
def new_post():
    """Business accounts upload an item (image + price) or a service
    (image + optional price + hours)"""
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in first')
        return redirect(url_for('login'))
    if session.get('account_type') != 'business': #fixed according to comments
        flash('Only business accounts can create postings')
        return redirect(url_for('index'))
    if request.method == 'GET':
        return render_template('new_post.html', page_title='New Posting')
    else:
        pathname = None
        try:
            post_type = request.form.get('post_type')
            title = request.form.get('title', '').strip()
            price = request.form.get('price', '').strip() or None
            description = request.form.get('description', '').strip() or None
            #datetime-local inputs reformat for MySQL
            start_time = request.form.get('start_time', '').replace('T', ' ')
            end_time = request.form.get('end_time', '').replace('T', ' ')
            f = request.files.get('pic')   #the image is optional
            if post_type not in ('item', 'scheduling'):
                flash('Choose item or scheduling')
                return render_template('new_post.html', page_title='New Posting')
            if not title:
                flash('Please give your posting a title')
                return render_template('new_post.html', page_title='New Posting')
            if post_type == 'item' and price is None:
                flash('Items need a price')
                return render_template('new_post.html', page_title='New Posting')
            if post_type == 'scheduling':
                if not (start_time and end_time):
                    flash('Services need a start and end time')
                    return render_template('new_post.html', page_title='New Posting')
                if start_time >= end_time:
                    flash('End time must be after start time')
                    return render_template('new_post.html', page_title='New Posting')
            has_image = f is not None and f.filename != ''
            if has_image:
                user_filename = f.filename
                # Layer 1: Check Extension
                if not allowed_file(user_filename):
                    flash('Invalid file extension. Allowed types: png, jpg, jpeg, gif.')
                    return render_template('new_post.html', page_title='New Posting')
                # Layer 3: Inspect Magic Bytes (File Content)
                header_bytes = f.read(2048)
                mime_type = magic.from_buffer(header_bytes, mime=True)
                f.seek(0)  # Reset stream position to the beginning before saving!
                if mime_type not in ALLOWED_MIME_TYPES:
                    flash('Uploaded file content does not match allowed image types.')
                    return render_template('new_post.html', page_title='New Posting')
                ext = user_filename.split('.')[-1]
            with dbi.connect() as conn:
                # insert first so the file can be named after its post_id
                post_id = posting_db.insert_posting(conn, account_id, post_type,
                                                    title, price, description)
                if has_image:
                    # Layer 2: Sanitize Filename
                    filename = secure_filename(f'{post_id}.{ext}')
                    pathname = os.path.join(app.config['UPLOADS'],filename)
                    f.save(pathname)
                    os.chmod(pathname, 0o444)    # readable by owner, group and others
                    posting_db.set_image(conn, post_id, filename)
                if post_type == 'scheduling':
                    posting_db.insert_time_slot(conn, post_id, start_time, end_time)
                conn.commit()
            flash('Upload successful')
            return redirect(url_for('show_post', post_id=post_id))
        except Exception as err:
            flash(f'Upload failed {err}')
            return render_template('new_post.html', page_title='New Posting')


@app.route('/my-postings/')
def my_postings():
    """List every posting the logged-in business has made"""
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in first')
        return redirect(url_for('login'))
    with dbi.connect() as conn:
        if not posting_db.is_business(conn, account_id):
            flash('Only business accounts have postings')
            return redirect(url_for('index'))
        posts = posting_db.get_postings_by_account(conn, account_id)
        followers = posting_db.count_followers(conn, account_id)
    return render_template('my_postings.html', page_title='My Postings',
                           posts=posts, followers=followers)

@app.route('/customer/<int:customer_id>')
def customer_profile(customer_id):
    """What a business sees about a customer: name, email, contact info,
    and any slots the customer has booked with this business."""
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in first')
        return redirect(url_for('login'))
    with dbi.connect() as conn:
        if not posting_db.is_business(conn, account_id):
            flash('Only business accounts can view customer profiles')
            return redirect(url_for('index'))
        customer = customer_db.get_customer(conn, customer_id)
        bookings = customer_db.get_bookings_with_business(conn, customer_id,
                                                          account_id)
        inquiries = customer_db.get_inquiries_with_business(conn, customer_id,
                                                            account_id)
    # Only show people who are this business's customers: they booked a slot or sent an inquiry. Same message whether or not the customer exists.
    if customer is None or not (bookings or inquiries):
        flash('You can only view your own customers')
        return redirect(url_for('index'))
    return render_template('customer.html', page_title=customer['username'],
                           customer=customer, bookings=bookings,
                           inquiries=inquiries)

@app.route('/customer-dashboard')
def customer_dashboard():
    """Show the customer's dashboard with their information and interactions."""
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in first')
        return redirect(url_for('login'))
    with dbi.connect() as conn:
        customer = customer_db.get_customer(conn, account_id)
        bookings = customer_db.get_bookings_with_business(conn, account_id, None)
        inquiries = customer_db.get_inquiries_with_business(conn, account_id, None)
        with dbi.dict_cursor(conn) as curs:
            curs.execute('''select * from following where cid = %s''', (account_id,))
            following = curs.fetchall()

            curs.execute('''select * from business where account_id in (select bid from following where cid = %s)''', (account_id,))
            businesses = curs.fetchall()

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
            limit 20''', (account_id,))
            postings = curs.fetchall()

            # Fetch time slots for each posting
            scheduling_ids = [p['post_id'] for p in postings if p['post_type'] == 'scheduling']
            slots_by_post = {}
            if scheduling_ids:
                placeholders = ', '.join(['%s'] * len(scheduling_ids))
                curs.execute(f'''select slot_id,post_id, start_time, end_time, customer_id
                from time_slot
                where post_id in ({placeholders})
                order by start_time asc''', tuple(scheduling_ids))
                for slot in curs.fetchall():
                    slots_by_post.setdefault(slot['post_id'], []).append(slot)
            for post in postings:
                post['time_slots'] = slots_by_post.get(post['post_id'], [])

            # Fetch comments and business replies for each posting
            post_ids = [p['post_id'] for p in postings]
            comments_by_post = {}
            if post_ids:
                placeholders = ', '.join(['%s'] * len(post_ids))
                curs.execute(f'''select c.post_id, c.uid, c.comment, c.reply, a.username
                from comments c
                left join account a on c.uid = a.account_id
                where c.post_id in ({placeholders})''', tuple(post_ids))
                for comment in curs.fetchall():
                    comments_by_post.setdefault(comment['post_id'], []).append(comment)
            for post in postings:
                post['comments'] = comments_by_post.get(post['post_id'], [])
            
    return render_template('customer-dash.html', page_title='Customer Dashboard',
                           customer=customer, bookings=bookings, inquiries=inquiries, following=following, businesses=businesses, postings=postings)

@app.route('/post/<int:post_id>')
def show_post(post_id):
    """Show one posting with its image, price and hours."""
    with dbi.connect() as conn:
        post = posting_db.get_posting(conn, post_id)
        if post is None:
            flash('No such posting')
            return redirect(url_for('index'))
        slots = posting_db.get_time_slots(conn, post_id)
        like_count = posting_db.count_likes(conn, post_id)
        comments = posting_db.get_comments(conn, post_id)
    # only the business that made this posting gets reply forms
    is_owner = session.get('account_id') == post['account_id']
    return render_template('post.html', page_title=post['title'],
                           post=post, slots=slots, like_count=like_count,
                           comments=comments, is_owner=is_owner)


@app.route('/reply/<int:post_id>/<int:uid>', methods=['POST'])
def reply_comment(post_id, uid):
    """The business that owns a posting replies to (or edits its reply
    to, or removes its reply to) customer uid's comment on the posting"""
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in first')
        return redirect(url_for('login'))
    remove = request.form.get('action') == 'remove'
    reply = request.form.get('reply', '').strip()
    if not remove and not reply:
        flash('Please enter a reply')
        return redirect(url_for('show_post', post_id=post_id))
    if len(reply) > 1000:
        flash('Replies can be at most 1000 characters')
        return redirect(url_for('show_post', post_id=post_id))
    with dbi.connect() as conn:
        post = posting_db.get_posting(conn, post_id)
        if post is None or post['account_id'] != account_id:
            flash('You can only reply to comments on your own postings')
            return redirect(url_for('index'))
        if not posting_db.comment_exists(conn, post_id, uid):
            flash('That comment no longer exists')
            return redirect(url_for('show_post', post_id=post_id))
        posting_db.set_reply(conn, post_id, uid, None if remove else reply)
        conn.commit()
    flash('Reply removed' if remove else 'Reply saved')
    return redirect(url_for('show_post', post_id=post_id))

@app.route('/post-image/<int:post_id>')
def post_image(post_id):
    """Send the image file for a posting"""
    with dbi.connect() as conn:
        post = posting_db.get_posting(conn, post_id)
    if post is None or post['image_link'] is None:
        flash('No image for that posting')
        return redirect(url_for('index'))
    return send_from_directory(app.config['UPLOADS'], post['image_link'])


@app.route('/search/')
def search():
    bname = request.args.get('search-bname')

    # If the user has not submitted a search, show the search form
    if not bname:
        return render_template('search.html', page_title="Search")   

    with dbi.connect() as conn:     
        with dbi.dict_cursor(conn) as curs:
            curs.execute('use szab304_db')
            curs.execute('''select business_name, account_id from business where business_name like %s''', ('%' + bname + '%'))
            businesses = curs.fetchall()
            #If there is no business with that in it's name, then flash a message and redirect user to their dashboard.
            if not businesses:
                flash(f'There is no business with {bname} in the name')
                return render_template('search.html', page_title='Search')
            return render_template('search.html', page_title = "Search", businesses=businesses)

@app.route('/getProfile/<account_id>')
def getProfile(account_id):
    account_type = session.get('account_type')
    with dbi.connect() as conn:
        with dbi.dict_cursor(conn) as curs:
            curs.execute('use szab304_db')
            curs.execute('''select contact_info, description, business_name from business where account_id = %s''', (account_id,))
            business = curs.fetchone()
            followers = posting_db.count_followers(conn, account_id)
            try:
                contact_info = business['contact_info']
            except:
                contact_info = "None"
            try:
                description = business['description']
            except:
                description = "None"
            try:
                business_name = business['business_name']
            except:
                business_name = "None"
            return render_template('business-profile.html', page_title=account_id, account_id=account_id, contact_info=contact_info, description=description, business_name=business_name, account_type=account_type, followers=followers)

@app.route('/follow/<account_id>', methods=['POST'])
def follow_business(account_id):
    # Implementation for following a business
    customer_id = session.get('account_id')
    business_id = request.form.get('business_id')
    with dbi.connect() as conn:
        with dbi.dict_cursor(conn) as curs:
            curs.execute('use szab304_db')
            try:
                curs.execute('''insert into following (cid, bid) values (%s, %s)''', (customer_id, business_id))
                flash('You are now following this business.')
            except IntegrityError:
                flash('You are already following this business.')
            conn.commit()
    return redirect(url_for('getProfile', account_id=account_id))

@app.route('/unfollow/<account_id>', methods=['POST'])
def unfollow_business(account_id):
    # Implementation for unfollowing a business
    customer_id = session.get('account_id')
    business_id = request.form.get('business_id')
    with dbi.connect() as conn:
        with dbi.dict_cursor(conn) as curs:
            curs.execute('use szab304_db')
            curs.execute('''delete from following where cid = %s and bid = %s''', (customer_id, business_id))
            flash('You have unfollowed this business.')
            conn.commit()
    return redirect(url_for('getProfile', account_id=account_id))

@app.route('/followed-businesses/')
def followed_businesses():
    customer_id = session.get('account_id')
    with dbi.connect() as conn:
        with dbi.dict_cursor(conn) as curs:
            curs.execute('use szab304_db')
            curs.execute('''select b.business_name, b.account_id from business b join following f on b.account_id = f.bid where f.cid = %s''', (customer_id,))
            businesses = curs.fetchall()
    return render_template('followed-businesses.html', page_title='Followed Businesses', businesses=businesses)

@app.route('/like/<post_id>', methods=['POST'])
def like_post(post_id):
    uid = session.get('account_id')
    with dbi.connect() as conn:
        with dbi.dict_cursor(conn) as curs:
            curs.execute('use szab304_db')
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

@app.route('/comment/<post_id>', methods=['POST'])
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
            curs.execute('use szab304_db')
            try:
                curs.execute('''insert into comments (post_id, uid, comment) values (%s, %s, %s)''', (post_id, uid, comment))
                flash('Comment added.')
            except IntegrityError:
                flash('You have already commented on this post.')
            conn.commit()
    return redirect(url_for('customer_dashboard', account_id=uid))

@app.route('/delete-comment/<post_id>', methods=['POST'])
def delete_comment(post_id):
    uid = session.get('account_id')
    if uid is None:
        flash('Please log in to delete comments.')
        return redirect(url_for('login'))

    with dbi.connect() as conn:
        with dbi.dict_cursor(conn) as curs:
            curs.execute('use szab304_db')
            curs.execute('''delete from comments where post_id = %s and uid = %s''', (post_id, uid))
            conn.commit()
            
    flash('Comment deleted.')
    return redirect(url_for('customer_dashboard', account_id=uid))

@app.route('/book-slot/<int:slot_id>', methods=['POST'])
def book_slot(slot_id):
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in to book slots.')
        return redirect(url_for('login'))

    with dbi.connect() as conn:
        with dbi.dict_cursor(conn) as curs:
            curs.execute('use szab304_db')
            rows = curs.execute('''update time_slot 
            set customer_id = %s 
            where slot_id = %s''', (account_id, slot_id))
            conn.commit()
    if rows == 0:
        flash('Slot is already booked or does not exist.')
    else:
        flash('Time slot booked successfully.')

    return redirect(url_for('customer_dashboard', account_id=account_id))

@app.route('/unbook-slot/<int:slot_id>', methods=['POST'])
def unbook_slot(slot_id):
    """Cancel a booking for a time slot. Only the customer who booked it can unbook it."""
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in to unbook slots.')
        return redirect(url_for('login'))

    with dbi.connect() as conn:
        with dbi.dict_cursor(conn) as curs:
            curs.execute('use szab304_db')
            rows = curs.execute('''update time_slot 
            set customer_id = NULL 
            where slot_id = %s and customer_id = %s''', (slot_id, account_id))
            conn.commit()
    if rows == 0:
        flash('You have not booked this slot or it does not exist.')
    else:
        flash('Time slot unbooked successfully.')

    return redirect(url_for('customer_dashboard', account_id=account_id))

if __name__ == '__main__':
    import sys, os
    if len(sys.argv) > 1:
        # arg, if any, is the desired port number
        port = int(sys.argv[1])
        assert(port>1024)
    else:
        port = os.getuid()
    app.debug = True
    app.run('0.0.0.0',port)
