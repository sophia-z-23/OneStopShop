/* Ajax tags: a business adds or removes tags on its profile or on its
   postings without reloading the page. The back end always answers with
   JSON: {error: false, tags: [...]} or {error: true, message: "..."}. */

// Redraw the tag list inside one .tag-box. Uses .text() so a tag can never
// be run as HTML (Jinja escapes for us on page load; here we must do it).
function showTags(box, tags) {
    var editable = box.attr('data-editable') === 'yes';
    var list = box.find('.tag-list').empty();
    if (tags.length === 0) {
        $('<li class="no-tags">').text('No tags yet').appendTo(list);
    }
    for (var i = 0; i < tags.length; i++) {
        var item = $('<li class="tag">').text(tags[i] + ' ');
        if (editable) {
            $('<button type="button" class="remove-tag">')
                .attr('data-tag', tags[i])
                .attr('aria-label', 'Remove tag ' + tags[i])
                .text('×')
                .appendTo(item);
        }
        item.appendTo(list);
    }
}

// Send one add or remove request; the callback updates the page.
function sendTagChange(box, data) {
    $.post(box.attr('data-url'), data, function (resp) {
        if (resp.error) {
            box.find('.tag-msg').text(resp.message);
        } else {
            showTags(box, resp.tags);
            box.find('.tag-msg').text('');
            box.find('input[name=tag]').val('');
        }
    });
}

// Delegated handlers, so they also work for buttons added after page load.
$('.tag-box').on('submit', '.add-tag-form', function (event) {
    event.preventDefault();   // send with Ajax instead of a normal form submit
    var box = $(this).closest('.tag-box');
    sendTagChange(box, {action: 'add', tag: $(this).find('input[name=tag]').val()});
});

$('.tag-box').on('click', '.remove-tag', function (event) {
    var box = $(this).closest('.tag-box');
    sendTagChange(box, {action: 'remove', tag: $(this).attr('data-tag')});
});