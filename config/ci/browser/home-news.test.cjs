const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const { JSDOM } = require('jsdom');

const webapp = path.resolve(__dirname, '../../../intermine/webapp/src/main/webapp');

async function newsRequests(t, feed) {
    const dom = new JSDOM('', { runScripts: 'outside-only' });
    t.after(() => dom.window.close());
    const window = dom.window;
    window.eval(fs.readFileSync(path.join(webapp, 'js/jquery-1.7.js'), 'utf8'));
    const calls = [];
    window.AjaxServices = { getNewsPreview(url) { calls.push(url); } };
    const jsp = fs.readFileSync(path.join(webapp, 'begin.jsp'), 'utf8');
    const script = jsp.match(/<script type="text\/javascript">([\s\S]*?)<\/script>/)[1]
        .replace(/<c:out[^>]*\/>/g, '')
        .replace("${WEB_PROPERTIES['project.rss']}", feed);
    window.eval(script);
    await new Promise(resolve => window.jQuery(resolve));
    return calls;
}

test('a mine without a news feed makes no DWR news request', async t => {
    assert.deepEqual(await newsRequests(t, ''), []);
});

test('a configured news feed is still requested', async t => {
    const feed = 'https://example.org/news.xml';
    assert.deepEqual(await newsRequests(t, feed), [feed]);
});
