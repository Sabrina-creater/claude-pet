/* Local adapter to an existing Claude extension controller. No subprocesses,
 * commands, focus changes, credential reads or permission-mode changes. */
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const net = require('node:net');
const crypto = require('node:crypto');

const PROTOCOL = 1;
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));

function install(context, controller, options = {}) {
    const directory = options.directory || path.join(os.homedir(), 'Library', 'Application Support', 'claude-pet', 'bridge');
    fs.mkdirSync(directory, {recursive: true, mode: 0o700});
    fs.chmodSync(directory, 0o700);
    const receiptDir = path.join(directory, 'receipts');
    fs.mkdirSync(receiptDir, {recursive: true, mode: 0o700});
    const token = crypto.randomBytes(32).toString('hex');
    const instance = `${process.pid}-${crypto.randomBytes(3).toString('hex')}`;
    const socketPath = path.join(directory, instance + '.sock');
    const descriptorPath = path.join(directory, instance + '.json');
    const active = new Map();
    const intents = new Map();
    const hooked = new Map();
    let stopped = false;

    const result = (status, message, extra = {}) => ({status, message, transport: 'claude-vscode-background', ...extra});
    function persist(id, answer) {
        const file = path.join(receiptDir, id + '.json');
        fs.writeFileSync(file + '.tmp', JSON.stringify(answer), {mode: 0o600});
        fs.renameSync(file + '.tmp', file);
    }
    function hook(comms) {
        if (hooked.has(comms)) return;
        const original = comms.transportMessage;
        const wrapped = function(channelId, message, done) {
            const content = message?.message?.content;
            const text = typeof content === 'string' ? content : (content || [])
                .filter(part => part.type === 'text').map(part => part.text).join('');
            const job = [...intents.values()].find(j => j.comms === comms &&
                ((j.accepted && message?.uuid === j.accepted.messageId) || text === j.request.text));
            if (job) {
                const channel = comms.channels.get(channelId) || comms.pendingChannels.get(channelId);
                // A page change while its async send was preparing must never
                // route this message into a different Claude process/session.
                if (!channel || channel.sessionId !== job.request.sessionId ||
                    Date.now() > job.request.expiresAt || job.accepted) {
                    job.rejected = true;
                    return;
                }
                const returned = original.call(this, channelId, message, done);
                job.accepted = {channelId, messageId: message.uuid};
                return returned;
            }
            return original.call(this, channelId, message, done);
        };
        comms.transportMessage = wrapped;
        hooked.set(comms, {original, wrapped});
    }
    async function pageRequest(comms, request, timeout = 4000) {
        const abort = new AbortController();
        const timer = setTimeout(() => abort.abort('Claude Pet page timeout'), timeout);
        try { return await comms.sendRequest('', request, abort.signal); }
        catch { return result('retry', '原页面后台通道尚未回应'); }
        finally { clearTimeout(timer); }
    }
    async function locate(sessionId) {
        const surfaces = [...controller.webviews].filter(w => w.isChatSurface);
        const matches = (await Promise.all(surfaces.map(async surface => {
            hook(surface.comms);
            const probe = await pageRequest(surface.comms, {type: 'pet_origin_probe', sessionId});
            return probe.sessionId === sessionId && probe.status === 'prepared'
                ? {comms: surface.comms, probe} : null;
        }))).filter(Boolean);
        return matches.length === 1 ? matches[0] : null;
    }
    async function dispatch(request) {
        if (request.token !== token || request.protocol !== PROTOCOL)
            return result('retry', '后台通道认证失败');
        if (request.operation === 'ping') return result('ready', 'Claude VS Code 后台通道已连接');
        if (!/^[a-f0-9-]{36}$/.test(request.sessionId || '') || !['probe', 'send'].includes(request.operation))
            return result('retry', '无效的会话请求');
        if (request.operation === 'send') {
            if (!/^[a-f0-9]{32}$/.test(request.requestId || '') || typeof request.text !== 'string' ||
                request.text.length > 4096 || !request.text.includes(`[Claude Pet wake:${request.requestId}]`) ||
                !Number.isFinite(request.expiresAt) || request.expiresAt > Date.now() + 30000 || Date.now() > request.expiresAt)
                return result('retry', '无效或过期的唤醒请求');
            const saved = path.join(receiptDir, request.requestId + '.json');
            if (fs.existsSync(saved)) return JSON.parse(fs.readFileSync(saved, 'utf8'));
            if (active.has(request.sessionId)) return result('retry', '原会话已有唤醒请求');
        }
        const found = await locate(request.sessionId);
        if (!found) return result('retry', '未找到唯一、已连接的原会话页面；请保留原 Claude 标签页');
        if (request.operation === 'probe') return result('prepared', '原页面后台通道已连接，可在锁屏时发送', found.probe);
        if (found.probe.pageId !== request.pageId || found.probe.lastUserId !== request.lastUserId)
            return result('cancelled', '原页面或用户消息已变化，取消本次唤醒');
        if (active.has(request.sessionId)) return result('retry', '原会话已有唤醒请求');
        const job = {...found, request};
        active.set(request.sessionId, job);
        intents.set(request.requestId, job);
        persist(request.requestId, result('uncertain', '发送意图已记录，等待原页面与原进程回执'));
        try {
            const answer = await pageRequest(found.comms, {...request, token: undefined, type: 'pet_origin_send'}, 12000);
            if (answer.status === 'submitted') {
                const until = Date.now() + 2000;
                while (!job.accepted && !job.rejected && Date.now() < until) await pause(25);
                if (!job.accepted || answer.sessionId !== request.sessionId || !answer.pageReceived ||
                    answer.channelId !== job.accepted.channelId || answer.messageId !== job.accepted.messageId)
                    return result('uncertain', '页面与原进程回执尚未同时确认');
                const received = {...answer, transport: 'claude-vscode-background', backendReceived: true,
                    message: '原页面和原 Claude 通道均已收到消息，等待会话存档确认'};
                persist(request.requestId, received);
                return received;
            }
            // A timed-out send may still reach a suspended webview. Its deadline
            // prevents a late send, but the caller must not retry an uncertain one.
            if (!answer.sessionId && answer.message === '原页面后台通道尚未回应')
                return result('uncertain', '后台请求回执超时，请核对原会话；不会重复发送');
            const final = job.accepted ? result('uncertain', '原进程收到消息，但页面回执不完整') : result(answer.status, answer.message);
            persist(request.requestId, final);
            return final;
        } finally { active.delete(request.sessionId); }
    }
    const server = net.createServer(socket => {
        socket.setEncoding('utf8');
        socket.setTimeout(20000, () => socket.destroy());
        socket.on('error', () => {});
        let buffer = '', handled = false;
        socket.on('data', data => {
            if (handled) return;
            buffer += data.toString('utf8');
            if (Buffer.byteLength(buffer) > 32768) { handled = true; socket.destroy(); return; }
            if (!buffer.includes('\n')) return;
            handled = true;
            let request;
            try { request = JSON.parse(buffer.split('\n')[0]); }
            catch { socket.end(JSON.stringify(result('retry', '请求格式无效')) + '\n'); return; }
            dispatch(request).catch(() => result('uncertain', '后台通道异常，请核对原会话'))
                .then(answer => { if (!socket.destroyed) socket.end(JSON.stringify(answer) + '\n'); });
        });
    });
    server.on('error', error => controller.output?.error?.('Claude Pet bridge: ' + error.message));
    server.listen(socketPath, () => {
        fs.chmodSync(socketPath, 0o600);
        fs.writeFileSync(descriptorPath, JSON.stringify({protocol: PROTOCOL, token, socket: socketPath,
            pid: process.pid, version: context.extension.packageJSON.version}), {mode: 0o600});
    });
    const disposable = {dispose() {
        if (stopped) return;
        stopped = true;
        server.close();
        for (const [comms, {original, wrapped}] of hooked) {
            if (comms.transportMessage === wrapped) comms.transportMessage = original;
        }
        for (const file of [socketPath, descriptorPath]) { try { fs.unlinkSync(file); } catch {} }
    }};
    context.subscriptions.push(disposable);
    return {...disposable, dispatch, ready: new Promise(resolve => server.once('listening', resolve)), token, socketPath};
}
module.exports = {install};
