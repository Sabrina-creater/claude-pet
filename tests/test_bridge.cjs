const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {install} = require('../bridge/host.cjs');
const {installPetOriginPage} = require('../bridge/webview.js');

const ID = '12345678-1234-4234-8234-123456789abc';
const OTHER = 'aaaaaaaa-1234-4234-8234-123456789abc';
const signal = value => ({value});
function fixture() {
    let draft = '', attached = false, sent = [];
    const session = {sessionId: signal(ID), internalId: 'original-page', claudeChannelId: 'original-channel',
        messages: signal([{type:'assistant', content:[]}, {type:'user', uuid:'previous', content:[]}]),
        busy:signal(false), isLoading:signal(false), showsAssistantReplies: () => true,
        permissionRequests:signal([]), userDialogRequests:signal([]),
        async send(text) {
            const message = {type:'user', uuid:'new-user', content:[{content:{type:'text', text}}]};
            this.messages.value.push(message);
            comms.transportMessage(this.claudeChannelId, {type:'user', uuid:message.uuid,
                message:{role:'user', content:[{type:'text', text}]}}, false);
        }};
    const sessions = {activeSession:signal(session)};
    const comms = {channels:new Map([['original-channel', {sessionId:ID}]]), pendingChannels:new Map(),
        transportMessage(channel, message) { sent.push({channel, message}); },
        sendRequest(channel, request) { return this.petOriginHandler(request); }};
    installPetOriginPage(comms, sessions, {
        querySelectorAll() { return [{textContent:draft}]; },
        querySelector() { return attached ? {} : null; }});
    return {session, sessions, comms, sent, draft: text => {draft=text;}, attach: () => {attached=true;}};
}
async function host(t, f) {
    const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'pet-'));
    const bridge = install({subscriptions:[], extension:{packageJSON:{version:'test'}}},
        {webviews:new Set([{isChatSurface:true, comms:f.comms}])}, {directory});
    await bridge.ready;
    t.after(() => {bridge.dispose(); fs.rmSync(directory, {recursive:true, force:true});});
    const request = async payload => bridge.dispatch({protocol:1, token:bridge.token, sessionId:ID, ...payload});
    const probe = await request({operation:'probe'});
    const send = (extra = {}) => request({operation:'send', pageId:probe.pageId, lastUserId:probe.lastUserId,
        requestId:'a'.repeat(32), text:`Continue [Claude Pet wake:${'a'.repeat(32)}]`,
        expiresAt:Date.now()+15000, ...extra});
    return {bridge, request, send, directory};
}

test('same page and original process acknowledge one turn, without GUI or focus', async t => {
    const f = fixture(), h = await host(t, f);
    const answer = await h.send();
    assert.equal(answer.status, 'submitted');
    assert.equal(answer.sessionId, ID);
    assert.equal(answer.pageReceived, true);
    assert.equal(answer.backendReceived, true);
    assert.equal(f.sent.length, 1);
    assert.equal(f.sent[0].channel, 'original-channel');
    assert.equal((await h.send()).messageId, answer.messageId);
    assert.equal(f.sent.length, 1, 'duplicate request must not send twice');
});
test('draft, attachment, busy, permission dialog, and session change never submit', async t => {
    for (const modify of [f=>f.draft('keep my draft'), f=>f.attach(), f=>f.session.busy.value=true,
        f=>f.session.permissionRequests.value=[{}], f=>f.sessions.activeSession.value.sessionId.value=OTHER]) {
        const f = fixture(), h = await host(t, f); modify(f);
        assert.notEqual((await h.send()).status, 'submitted');
        assert.equal(f.sent.length, 0);
    }
});
test('failed transcript loads wait, while completed loads and legacy sessions can submit', async t => {
    for (const [loadFailed, status, sent] of [[true, 'retry', 0], [false, 'submitted', 1], [undefined, 'submitted', 1]]) {
        const f = fixture(), h = await host(t, f);
        if (loadFailed !== undefined) f.session.loadFailed = signal(loadFailed);
        assert.equal((await h.send()).status, status);
        assert.equal(f.sent.length, sent);
    }
});
test('manual continuation after probe cancels pending wake', async t => {
    const f = fixture(), h = await host(t, f);
    f.session.messages.value.push({type:'user', uuid:'manual', content:[]});
    assert.equal((await h.send()).status, 'cancelled');
    assert.equal(f.sent.length, 0);
});
test('a user quoting an old wake marker remains a normal original-client message', async t => {
    const f = fixture(), h = await host(t, f);
    assert.equal((await h.send()).status, 'submitted');
    f.comms.transportMessage('original-channel', {type:'user', uuid:'manual-followup',
        message:{content:[{type:'text', text:`Please explain the previous [Claude Pet wake:${'a'.repeat(32)}] message.`}]}}, false);
    assert.equal(f.sent.length, 2);
    assert.equal(f.sent[1].message.uuid, 'manual-followup');
});
test('wrong backend session is blocked even if page claims correct ID', async t => {
    const f = fixture(), h = await host(t, f);
    f.comms.channels.get('original-channel').sessionId=OTHER;
    assert.equal((await h.send()).status, 'uncertain');
    assert.equal(f.sent.length, 0);
});
test('backend ack without page ack is uncertain and never retried', async t => {
    const f = fixture(), h = await host(t, f);
    const original = f.comms.petOriginHandler;
    f.comms.petOriginHandler = async request => {
        const result = await original(request);
        return request.type==='pet_origin_send' ? {status:'retry', message:'ack lost'} : result;
    };
    assert.equal((await h.send()).status, 'uncertain');
    assert.equal((await h.send()).status, 'uncertain');
    assert.equal(f.sent.length, 1);
});
test('expired request and wrong authentication do not submit', async t => {
    const f = fixture(), h = await host(t, f);
    assert.equal((await h.send({expiresAt:Date.now()-1})).status, 'retry');
    assert.equal((await h.request({operation:'send', token:'wrong'})).status, 'retry');
    assert.equal(f.sent.length, 0);
    assert.equal(fs.statSync(h.directory).mode & 0o777, 0o700);
    assert.equal(fs.statSync(h.bridge.socketPath).mode & 0o777, 0o600);
});
test('late backend delivery is rejected after the request expired', async t => {
    const f = fixture(), h = await host(t, f);
    let delayed;
    f.session.send = async function(text) {
        this.messages.value.push({type:'user', uuid:'late', content:[{content:{type:'text', text}}]});
        delayed = () => f.comms.transportMessage('original-channel', {type:'user', uuid:'late', message:{content:text}}, false);
    };
    assert.equal((await h.send({expiresAt:Date.now()+50})).status, 'uncertain');
    delayed();
    assert.equal(f.sent.length, 0);
});
