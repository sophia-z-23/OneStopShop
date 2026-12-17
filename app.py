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
import tag_db
import offer_db
import inquiry_db

# we need a secret_key to use flash() and sessions
app.secret_key = secrets.token_hex()
#app.config['UPLOADS'] = os.path.join(app.root_path, 'uploads')
app.config['UPLOADS'] = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
os.makedirs(app.config['UPLOADS'], exist_ok=True)  # create the uploads folder if it doesn't exist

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
    """Show the customer's main feed which lists all recent postings from all businesses."""
    filter_mode = request.args.get('filter')
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in first')
        return redirect(url_for('login'))
        
    with dbi.connect() as conn:
        customer = customer_db.get_customer(conn, account_id)
        bookings = customer_db.get_bookings_with_business(conn, account_id, None)
        offers = offer_db.get_offers_by_customer(conn, account_id)
        inquiries = inquiry_db.get_inquiries_by_customer(conn, account_id)
        businesses = customer_db.get_followed_businesses(conn, account_id)

        if filter_mode == 'following':
            postings = customer_db.get_followed_postings(conn, account_id, limit=50)
        else:
            postings = customer_db.get_postings(conn, account_id, limit=50)

        for post in postings:
            if post['post_type'] == 'scheduling':
                post['time_slots'] = posting_db.get_time_slots(conn, post['post_id'])
            else:
                post['time_slots'] = []
            post['comments'] = posting_db.get_comments(conn, post['post_id'])

        return render_template('main.html', page_title='Feed',
                           customer=customer, bookings=bookings, offers=offers, inquiries=inquiries,
                           businesses=businesses, postings=postings, filter_mode=filter_mode)
    #return render_template('main.html', page_title='Main Page')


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
            # optional tags separated by commas, e.g. "Vegan, gluten free";
            # stored lowercase with single spaces, with repeats dropped
            tag_names = []
            for part in request.form.get('tags', '').split(','):
                name = ' '.join(part.split()).lower()
                if name and name not in tag_names:
                    tag_names.append(name)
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
            if len(tag_names) > MAX_TAGS:
                flash(f'A posting can have at most {MAX_TAGS} tags')
                return render_template('new_post.html', page_title='New Posting')
            for name in tag_names:
                if len(name) > 30:
                    flash('Tags can be at most 30 characters')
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
                for name in tag_names:
                    tag_db.add_post_tag(conn, post_id, name)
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
        for post in posts:
            post['tags'] = tag_db.get_post_tags(conn, post['post_id'])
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
        offers = offer_db.get_offers_with_business(conn, customer_id,
                                                   account_id)
    # Only show people who are this business's customers: they booked a slot or sent an inquiry. Same message whether or not the customer exists.
    if customer is None or not (bookings or offers):
        flash('You can only view your own customers')
        return redirect(url_for('index'))
    return render_template('customer.html', page_title=customer['username'],
                           customer=customer, bookings=bookings,
                           offers= offers)

@app.route('/post/<int:post_id>')
def show_post(post_id):
    """Show one posting with its image, price and hours."""
    with dbi.connect() as conn:
        post = posting_db.get_posting(conn, post_id)
        if post is None:
            flash('No such posting')
            return redirect(url_for('index'))
        # only the business that made this posting gets reply forms and
        # sees who booked each slot and the offers on it
        is_owner = session.get('account_id') == post['account_id']
        if post['status'] != 'active' and not is_owner:
            flash('This posting is no longer available')
            return redirect(url_for('index'))
        if is_owner:
            slots = posting_db.get_time_slots_with_customers(conn, post_id)
            offers = offer_db.get_offers_for_post(conn, post_id)
            inquiries = inquiry_db.get_inquiries_for_post(conn, post_id)
        else:
            slots = posting_db.get_time_slots(conn, post_id)
            offers = []
            inquiries = []
        # a logged-in customer can make offers on items and see their own offers
        is_customer = session.get('account_type') == 'customer'
        if is_customer:
            my_offers = offer_db.get_customer_offers_for_post(
                conn, session.get('account_id'), post_id)
            my_inquiries = inquiry_db.get_customer_inquiries_for_post(
                conn, session.get('account_id'), post_id)
        else:
            my_offers = []
            my_inquiries = []
        like_count = posting_db.count_likes(conn, post_id)
        comments = posting_db.get_comments(conn, post_id)
        tags = tag_db.get_post_tags(conn, post_id)
    return render_template('post.html', page_title=post['title'],
                           post=post, slots=slots, like_count=like_count,
                           comments=comments, is_owner=is_owner, tags=tags,
                           offers=offers, my_offers=my_offers,
                           inquiries=inquiries, my_inquiries=my_inquiries,
                           is_customer=is_customer)

@app.route('/post/<int:post_id>/status', methods=['POST'])
def set_post_status(post_id):
    """The owner takes a posting down (hidden from feed and search) or puts
    it back up"""
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in first')
        return redirect(url_for('login'))
    action = request.form.get('action')
    if action not in ('take_down', 'put_back'):
        flash('Unknown action')
        return redirect(url_for('my_postings'))
    with dbi.connect() as conn:
        post = posting_db.get_posting(conn, post_id)
        if post is None or post['account_id'] != account_id:
            flash('You can only change your own postings')
            return redirect(url_for('index'))
        posting_db.set_status(conn, post_id,
                              'active' if action == 'put_back' else 'inactive')
        conn.commit()
    if action == 'take_down':
        flash(f"Took down {post['title'] or 'the posting'}: it no longer appears in feeds or search")
    else:
        flash(f"{post['title'] or 'The posting'} is visible again")
    if request.form.get('return_to') == 'post':
        return redirect(url_for('show_post', post_id=post_id))
    return redirect(url_for('my_postings'))

@app.route('/post/<int:post_id>/offer', methods=['POST'])
def make_offer(post_id):
    """A customer offers a price (and an optional message) for an item"""
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in first')
        return redirect(url_for('login'))
    if session.get('account_type') != 'customer':
        flash('Only customers can make offers')
        return redirect(url_for('show_post', post_id=post_id))
    try:
        price = round(float(request.form.get('price', '')), 2)
    except ValueError:
        flash('Please enter your offer as a number, e.g. 12.50')
        return redirect(url_for('show_post', post_id=post_id))
    if price <= 0 or price > 999999.99:
        flash('Offers must be between $0.01 and $999,999.99')
        return redirect(url_for('show_post', post_id=post_id))
    message = request.form.get('message', '').strip() or None
    if message is not None and len(message) > 1000:
        flash('Messages can be at most 1000 characters')
        return redirect(url_for('show_post', post_id=post_id))
    with dbi.connect() as conn:
        post = posting_db.get_posting(conn, post_id)
        if post is None or post['status'] != 'active':
            flash('This posting is no longer available')
            return redirect(url_for('index'))
        if post['post_type'] != 'item':
            flash('Offers can only be made on items')
            return redirect(url_for('show_post', post_id=post_id))
        offer_db.make_offer(conn, account_id, post_id, price, message)
        conn.commit()
    flash(f'Your offer of ${price:.2f} was sent to the business')
    return redirect(url_for('show_post', post_id=post_id))


@app.route('/offers/')
def business_offers():
    """A business sees every offer on its items, pending ones first"""
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in first')
        return redirect(url_for('login'))
    if session.get('account_type') != 'business':
        flash('Only business accounts receive offers')
        return redirect(url_for('index'))
    with dbi.connect() as conn:
        offers = offer_db.get_offers_for_business(conn, account_id)
    pending = [o for o in offers if o['status'] == 'pending']
    answered = [o for o in offers if o['status'] != 'pending']
    return render_template('offers.html', page_title='Offers',
                           pending=pending, answered=answered)


@app.route('/offers/<int:offer_id>/status', methods=['POST'])
def answer_offer(offer_id):
    """The business that owns the item accepts or declines a pending offer.
    Accepting takes the item down and declines its other pending offers"""
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in first')
        return redirect(url_for('login'))
    action = request.form.get('action')
    if action not in ('accept', 'decline'):
        flash('Unknown action')
        return redirect(url_for('business_offers'))
    with dbi.connect() as conn:
        offer = offer_db.get_offer(conn, offer_id)
        if offer is None or offer['business_id'] != account_id:
            flash('You can only answer offers on your own postings')
            return redirect(url_for('index'))
        if offer['status'] != 'pending':
            flash(f"That offer was already {offer['status']}")
            return redirect(url_for('business_offers'))
        if action == 'accept':
            offer_db.set_offer_status(conn, offer_id, 'accepted')
            offer_db.decline_other_offers(conn, offer['post_id'], offer_id)
            posting_db.set_status(conn, offer['post_id'], 'inactive')
        else:
            offer_db.set_offer_status(conn, offer_id, 'declined')
        conn.commit()
    item = offer['title'] or 'the item'
    if action == 'accept':
        flash(f"Accepted the ${offer['price']:.2f} offer for {item}. "
              f"{item} was taken down and its other pending offers were declined.")
    else:
        flash(f"Declined the ${offer['price']:.2f} offer for {item}")
    if request.form.get('return_to') == 'post':
        return redirect(url_for('show_post', post_id=offer['post_id']))
    return redirect(url_for('business_offers'))


@app.route('/post/<int:post_id>/inquiry', methods=['POST'])
def send_inquiry(post_id):
    """A customer sends the business a private question about a posting"""
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in first')
        return redirect(url_for('login'))
    if session.get('account_type') != 'customer':
        flash('Only customers can send inquiries')
        return redirect(url_for('show_post', post_id=post_id))
    message = request.form.get('message', '').strip()
    if not message:
        flash('Please enter your inquiry')
        return redirect(url_for('show_post', post_id=post_id))
    if len(message) > 1000:
        flash('Inquiries can be at most 1000 characters')
        return redirect(url_for('show_post', post_id=post_id))
    with dbi.connect() as conn:
        post = posting_db.get_posting(conn, post_id)
        if post is None or post['status'] != 'active':
            flash('This posting is no longer available')
            return redirect(url_for('index'))
        inquiry_db.make_inquiry(conn, account_id, post_id, message)
        conn.commit()
    flash('Your inquiry was sent. Only the business can see it.')
    return redirect(url_for('show_post', post_id=post_id))


@app.route('/inquiry/<int:inquiry_id>/reply', methods=['POST'])
def reply_inquiry(inquiry_id):
    """The business that owns the posting replies to (or edits, or removes
    its reply to) an inquiry, only the customer who sent it sees the reply"""
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in first')
        return redirect(url_for('login'))
    remove = request.form.get('action') == 'remove'
    reply = request.form.get('reply', '').strip()
    with dbi.connect() as conn:
        inquiry = inquiry_db.get_inquiry(conn, inquiry_id)
        if inquiry is None or inquiry['business_id'] != account_id:
            flash('You can only reply to inquiries on your own postings')
            return redirect(url_for('index'))
        post_id = inquiry['post_id']
        if not remove and not reply:
            flash('Please enter a reply')
            return redirect(url_for('show_post', post_id=post_id))
        if len(reply) > 1000:
            flash('Replies can be at most 1000 characters')
            return redirect(url_for('show_post', post_id=post_id))
        inquiry_db.set_reply(conn, inquiry_id, None if remove else reply)
        conn.commit()
    flash('Reply removed' if remove else 'Reply sent')
    return redirect(url_for('show_post', post_id=post_id))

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


MAX_TAGS = 10   # max tags one business or one posting can have


def check_tag(action, tag):
    """Return an error message for a bad tag request, or None if it's fine"""
    if action not in ('add', 'remove'):
        return 'Unknown action'
    if not tag:
        return 'Please enter a tag'
    if len(tag) > 30:
        return 'Tags can be at most 30 characters'
    return None


@app.route('/tags/business/', methods=['POST'])
def business_tags():
    """Ajax: the logged-in business adds or removes one of its own tags.
    Responds with JSON: {'error': False, 'tags': [...]} or
    {'error': True, 'message': ...}."""
    account_id = session.get('account_id')
    if account_id is None:
        return jsonify({'error': True, 'message': 'Please log in first'})
    if session.get('account_type') != 'business':
        return jsonify({'error': True, 'message': 'Only business accounts can add tags'})
    action = request.form.get('action')
    # tags are stored lowercase with single spaces, "Xxxx " = "xxxx"
    tag = ' '.join(request.form.get('tag', '').split()).lower()
    error = check_tag(action, tag)
    if error:
        return jsonify({'error': True, 'message': error})
    with dbi.connect() as conn:
        tags = tag_db.get_business_tags(conn, account_id)
        if action == 'add':
            if tag not in tags and len(tags) >= MAX_TAGS:
                return jsonify({'error': True, 'message': f'You can have at most {MAX_TAGS} tags'})
            tag_db.add_business_tag(conn, account_id, tag)
        else:
            tag_db.remove_business_tag(conn, account_id, tag)
        conn.commit()
        tags = tag_db.get_business_tags(conn, account_id)
    return jsonify({'error': False, 'tags': tags})


@app.route('/tags/post/<int:post_id>', methods=['POST'])
def post_tags(post_id):
    """Ajax: the business that owns a posting adds or removes one of its
    tags. Responds with JSON: {'error': False, 'tags': [...]} or
    {'error': True, 'message': ...}."""
    account_id = session.get('account_id')
    if account_id is None:
        return jsonify({'error': True, 'message': 'Please log in first'})
    action = request.form.get('action')
    tag = ' '.join(request.form.get('tag', '').split()).lower()
    error = check_tag(action, tag)
    if error:
        return jsonify({'error': True, 'message': error})
    with dbi.connect() as conn:
        post = posting_db.get_posting(conn, post_id)
        if post is None or post['account_id'] != account_id:
            return jsonify({'error': True, 'message': 'You can only tag your own postings'})
        tags = tag_db.get_post_tags(conn, post_id)
        if action == 'add':
            if tag not in tags and len(tags) >= MAX_TAGS:
                return jsonify({'error': True, 'message': f'A posting can have at most {MAX_TAGS} tags'})
            tag_db.add_post_tag(conn, post_id, tag)
        else:
            tag_db.remove_post_tag(conn, post_id, tag)
        conn.commit()
        tags = tag_db.get_post_tags(conn, post_id)
    return jsonify({'error': False, 'tags': tags})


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
    bname = request.args.get('search-bname', '').strip()
    if not bname:
        flash('Please enter a business name to search for')
        return render_template('search.html')
    with dbi.connect() as conn:
        businesses = customer_db.search_business_name(conn, bname)
    if not businesses:
        flash('No businesses found matching your search')
    return render_template('search.html', businesses=businesses, query=bname)

@app.route('/search-business-tags/')
def search_business_tags():
    tag_query = request.args.get('search-business-tag', '').strip()
    if not tag_query:
        flash('Please enter a tag to search for')
        return render_template('search.html')
    with dbi.connect() as conn:
        businesses = customer_db.search_business_tags(conn, tag_query)
    if not businesses:
        flash('No businesses found matching your search')
    return render_template('search.html', businesses=businesses, query=tag_query)

@app.route('/search-post-tags/')
def search_post_tags():
    tag_query = request.args.get('search-post-tag', '').strip()
    if not tag_query:
        flash('Please enter a tag to search for')
        return render_template('search.html')
    with dbi.connect() as conn:
        postings = customer_db.search_post_tags(conn, tag_query)
    if not postings:
        flash('No postings found matching your search')
    return render_template('search.html', postings=postings, query=tag_query)

@app.route('/profile/edit/', methods=['POST'])
def edit_profile():
    """A business changes its own contact email and description"""
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in first')
        return redirect(url_for('login'))
    if session.get('account_type') != 'business':
        flash('Only business accounts have a profile to edit')
        return redirect(url_for('index'))
    contact_info = request.form.get('contact_info', '').strip() or None
    description = request.form.get('description', '').strip() or None
    if contact_info is not None:
        if len(contact_info) > 250 or '@' not in contact_info:
            flash('Please enter a valid email address (at most 250 characters)')
            return redirect(url_for('getProfile', account_id=account_id))
    if description is not None and len(description) > 500:
        flash('The description can be at most 500 characters')
        return redirect(url_for('getProfile', account_id=account_id))
    with dbi.connect() as conn:
        customer_db.update_business_profile(conn, account_id, contact_info,
                                            description)
        conn.commit()
    flash('Profile updated')
    return redirect(url_for('getProfile', account_id=account_id))


@app.route('/my-account/')
def my_account():
    """A customer's own profile, where they can see and edit their email"""
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in first')
        return redirect(url_for('login'))
    if session.get('account_type') != 'customer':
        flash('Only customers have this page')
        return redirect(url_for('index'))
    with dbi.connect() as conn:
        customer = customer_db.get_customer(conn, account_id)
    return render_template('my_account.html', page_title=customer['username'],
                           customer=customer)


@app.route('/account/email/', methods=['POST'])
def edit_customer_email():
    """A customer changes the email they registered with"""
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in first')
        return redirect(url_for('login'))
    if session.get('account_type') != 'customer':
        flash('Only customers can change their email here')
        return redirect(url_for('index'))
    email = request.form.get('email', '').strip()
    if len(email) > 250 or '@' not in email:
        flash('Please enter a valid email address (at most 250 characters)')
        return redirect(url_for('my_account'))
    with dbi.connect() as conn:
        customer_db.update_customer_email(conn, account_id, email)
        conn.commit()
    flash('Email updated')
    return redirect(url_for('my_account'))

@app.route('/my-customers/')
def my_customers():
    """List the logged-in business's customers: everyone who booked one of
    its time slots or sent it an inquiry"""
    account_id = session.get('account_id')
    if account_id is None:
        flash('Please log in first')
        return redirect(url_for('login'))
    if session.get('account_type') != 'business':
        flash('Only business accounts have customers')
        return redirect(url_for('index'))
    with dbi.connect() as conn:
        customers = customer_db.get_customers_of_business(conn, account_id)
    return render_template('my_customers.html', page_title='My Customers',
                           customers=customers)

@app.route('/getProfile/<account_id>')
def getProfile(account_id):
    account_type = session.get('account_type')
    with dbi.connect() as conn:
        business = customer_db.get_business_profile(conn, account_id)
        if business is None:
            flash('No such business')
            return redirect(url_for('index'))
        followers = posting_db.count_followers(conn, account_id)
        tags = tag_db.get_business_tags(conn, account_id)
    # only the business itself can edit tags and profile
    can_edit_tags = str(session.get('account_id')) == str(account_id)
    contact_info = business['contact_info'] if business else None
    description = business['description'] if business else None
    business_name = business['business_name'] if business else None
    return render_template('business-profile.html', account_id=account_id, account_type=account_type, business_name=business_name, contact_info=contact_info, description=description, 
                           followers=followers, tags=tags, can_edit_tags=can_edit_tags)
                           
@app.route('/follow/<account_id>', methods=['POST'])
def follow_business(account_id):
    customer_id = session.get('account_id')
    if customer_id is None:
        flash('You must be logged in to follow a business')
        return redirect(url_for('index'))
    if session.get('account_type') != 'customer':
        flash('Only customers can follow a business')
        return redirect(url_for('index'))
    with dbi.connect() as conn:
        added = customer_db.follow_business(conn, customer_id, account_id)
    if added:
        flash('Business followed')
    else:
        flash('Business already followed')
    return redirect(url_for('getProfile', account_id=account_id))

@app.route('/unfollow/<account_id>', methods=['POST'])
def unfollow_business(account_id):
    customer_id = session.get('account_id')
    if customer_id is None:
        flash('You must be logged in to unfollow a business')
        return redirect(url_for('index'))
    if session.get('account_type') != 'customer':
        flash('Only customers can unfollow a business')
        return redirect(url_for('index'))
    with dbi.connect() as conn:
        unfollowed = customer_db.unfollow_business(conn, customer_id, account_id)
    if unfollowed:
        flash('Business unfollowed')
    else:
        flash('Business not followed')
    return redirect(url_for('getProfile', account_id=account_id))

@app.route('/followed-businesses/')
def followed_businesses():
    """Show the list of businesses the logged-in customer follows."""
    customer_id = session.get('account_id')
    if customer_id is None:
        flash('You must be logged in to view followed businesses')
        return redirect(url_for('index'))

    with dbi.connect() as conn:
        businesses = customer_db.get_followed_businesses(conn, customer_id)
    return render_template('followed-businesses.html', page_title='Followed Businesses', businesses=businesses)

def redirect_back(default_endpoint='index'):
    next_url = request.form.get('next', '')
    is_local_path = (
        next_url.startswith('/')
        and not next_url.startswith('//')
        and not next_url.startswith('/\\')
    )
    if is_local_path:
        return redirect(next_url)
    return redirect(url_for(default_endpoint))

@app.route('/like/<post_id>', methods=['POST'])
def like_post(post_id):
    account_id = session.get('account_id')
    if account_id is None:
        flash('You must be logged in to like a post')
        return redirect(url_for('index'))
    if session.get('account_type') != 'customer':
        flash('Only customers can like a post')
        return redirect(url_for('index'))

    with dbi.connect() as conn:
        post = posting_db.get_posting(conn, post_id)
        if post is None or post['status'] != 'active':
            flash('This posting is no longer available')
            return redirect(url_for('index'))
        liked = posting_db.toggle_like(conn, post_id, account_id)
    if liked:
        flash('Post liked')
    else:
        flash('Post unliked')
    return redirect_back()

@app.route('/comment/<post_id>', methods=['POST'])
def comment_post(post_id):
    account_id = session.get('account_id')
    if account_id is None:
        flash('You must be logged in to comment')
        return redirect(url_for('index'))
    if session.get('account_type') != 'customer':
        flash('Only customers can comment')
        return redirect(url_for('index'))
    
    comment = (request.form.get('comment', '')).strip()
    if not comment:
        flash('Comment cannot be empty')
        return redirect(url_for('index'))
    
    with dbi.connect() as conn:
        added = posting_db.add_comment(conn, post_id, account_id, comment)
    if added:
        flash('Comment added')
    else:
        flash('Failed to add comment')
    return redirect_back()

@app.route('/delete-comment/<post_id>', methods=['POST'])
def delete_comment(post_id):
    account_id = session.get('account_id')
    if account_id is None:
        flash('You must be logged in to delete a comment')
        return redirect(url_for('index'))
    if session.get('account_type') != 'customer':
        flash('Only customers can delete a comment')
        return redirect(url_for('index'))
    
    with dbi.connect() as conn:
        deleted = posting_db.delete_comment(conn, post_id, account_id)
    if deleted:
        flash('Comment deleted')
    else:
        flash('Failed to delete comment')
    return redirect_back()

@app.route('/book-slot/<int:slot_id>', methods=['POST'])
def book_slot(slot_id):
    account_id = session.get('account_id')
    if account_id is None:
        flash('You must be logged in to book a slot')
        return redirect(url_for('index'))
    if session.get('account_type') != 'customer':
        flash('Only customers can book a slot')
        return redirect(url_for('index'))

    with dbi.connect() as conn:
        booked = posting_db.book_slot(conn, slot_id, account_id)
    if booked:
        flash('Slot booked')
    else:
        flash('Failed to book slot')
    return redirect_back()

@app.route('/unbook-slot/<int:slot_id>', methods=['POST'])
def unbook_slot(slot_id):
    account_id = session.get('account_id')
    if account_id is None:
        flash('You must be logged in to unbook a slot')
        return redirect(url_for('index'))
    if session.get('account_type') != 'customer':
        flash('Only customers can unbook a slot')
        return redirect(url_for('index'))

    with dbi.connect() as conn:
        unbooked = posting_db.unbook_slot(conn, slot_id, account_id)
    if unbooked:
        flash('Slot unbooked')
    else:
        flash('Failed to unbook slot')
    return redirect_back()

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
