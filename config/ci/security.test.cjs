const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const { test } = require('node:test');
const { browserSession } = require('./browser-session.cjs');

assert.ok(process.env.TESTMODEL_URL, 'TESTMODEL_URL must identify the disposable test mine');
const mine = new URL(process.env.TESTMODEL_URL.replace(/\/$/, '') + '/');
assert.ok(['localhost', '127.0.0.1', '[::1]'].includes(mine.hostname),
    'Security regressions must run against a loopback test mine');

async function dwrSession() {
    const browser = browserSession(mine);
    await browser.request('begin.do');
    const engine = await browser.request('dwr/engine.js');
    const match = engine.match(/_origScriptSessionId\s*=\s*"([^"]+)"/);
    assert.ok(match, 'DWR must supply a script session identifier');
    async function call(method, parameters = [], script = 'AjaxServices') {
        const body = [
            'callCount=1', `page=${mine.pathname}begin.do`,
            `httpSessionId=${browser.cookies.get('JSESSIONID') || ''}`,
            `scriptSessionId=${match[1]}${randomUUID()}`, `c0-scriptName=${script}`,
            `c0-methodName=${method}`, 'c0-id=0',
            ...parameters.map((value, index) => `c0-param${index}=string:${value}`),
            'batchId=0', '',
        ].join('\n');
        return browser.request(`dwr/call/plaincall/${script}.${method}.dwr`, {
            method: 'POST', headers: { 'Content-Type': 'text/plain' }, body,
        });
    }
    return { browser, call };
}

test('DWR debug pages are unavailable while the client engine remains available', async () => {
    const browser = browserSession(mine);
    await browser.request('begin.do');
    await browser.request('dwr/engine.js');
    for (const path of ['dwr/index.html', 'dwr/test/AjaxServices', 'dwr/test/TrackAjaxServices']) {
        await browser.request(path, {}, 501);
    }
});

test('DWR blocks GET calls with the legacy Safari exception disabled', async () => {
    const browser = browserSession(mine);
    await browser.request('begin.do');
    const parameters = new URLSearchParams({ callCount: '0', batchId: '0',
        page: `${mine.pathname}begin.do`, scriptSessionId: randomUUID(),
        httpSessionId: browser.cookies.get('JSESSIONID') || '' });
    const response = await browser.request(
        `dwr/call/plaincall/AjaxServices.getContent.dwr?${parameters}`);
    assert.match(response, /GET Disalowed/);
    assert.ok(!response.includes('_remoteHandleCallback('));
});

test('query loading rejects DOCTYPE and malformed XML without echoing input', async () => {
    const browser = browserSession(mine);
    await browser.request('begin.do');
    const marker = `security-${randomUUID()}`;
    const query = '<query model="testmodel" view="Employee.name"/>';
    for (const xml of [`<!DOCTYPE query [<!ENTITY marker "${marker}">]>${query}`,
        `<query ${marker}`, '<query/>']) {
        const page = await browser.request('loadQuery.do?method=xml', {
            method: 'POST', body: new URLSearchParams({ query: xml }),
        }, 400);
        assert.ok(!page.includes(marker), 'Invalid XML must not be reflected in the error page');
    }
    await browser.request('loadQuery.do?method=xml', {
        method: 'POST', body: new URLSearchParams({ query }),
    });
});

test('anonymous requests cannot export tags, import tags, or run administrator actions', async () => {
    const browser = browserSession(mine);
    await browser.request('begin.do');
    for (const path of ['exportTags.do', 'importTags.do', 'summariseTemplates.do',
        'modifySuperUser.do', 'showProperties.do', 'initUsers.do']) {
        await browser.request(path, { method: 'POST', body: new URLSearchParams() }, 403);
    }
});

test('query services reject external DTDs and still accept ordinary XML', async () => {
    const query = '<query model="testmodel" view="Employee.name"/>';
    for (const [xml, status] of [[query, 200], ['\n' + query, 200],
        ['<?xml version="1.0"?>' + query, 200], ['<!-- query -->' + query, 200],
        ['<!DOCTYPE query SYSTEM "http://127.0.0.1:1/security.dtd">' + query, 400]]) {
        const url = new URL('service/query/results', mine);
        url.search = new URLSearchParams({ query: xml, format: 'json', size: '1' });
        const response = await fetch(url, { signal: AbortSignal.timeout(15000) });
        const body = await response.text();
        assert.equal(response.status, status, body);
        if (status === 400) assert.match(body, /DOCTYPE/);
        else assert.equal(JSON.parse(body).results.length, 1);
    }
});

test('DWR rejects anonymous API key changes and template computation', async () => {
    const { call } = await dwrSession();
    for (const method of ['generateApiKey', 'deleteApiKey', 'preCompute', 'summarise']) {
        const result = await call(method, ['superuser@intermine.org']);
        assert.match(result, /_remoteHandleCallback\('0','0',null\)/);
    }
    const result = await call('deleteTag', ['im:public', 'security-test-list', 'bag']);
    assert.match(result, /Deleting tag failed/);
});

test('DWR refuses unconfigured news URLs without fetching them', async () => {
    const { call } = await dwrSession();
    const result = await call('getNewsPreview', ['http://127.0.0.1:1/security-test']);
    assert.match(result, /_remoteHandleCallback\('0','0',""\)/);
});
