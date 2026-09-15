/* Installed into the version-checked Claude webview bundle by bridge_install.py.
 * Use the page's Session.send and message store, never DOM input or a new client. */
function installPetOriginPage(connection, sessions, doc = document) {
    const receipts = new Map();
    const value = signal => signal?.value;
    const textOf = message => (message?.content || []).map(part =>
        (part.content || part).type === 'text' ? (part.content || part).text : '').join('');
    const reply = (status, message, extra = {}) => ({status, message, ...extra});
    const inspect = request => {
        const session = value(sessions.activeSession);
        if (!session || value(session.sessionId) !== request.sessionId)
            return reply('missing', '此页面未打开目标会话');
        const messages = value(session.messages) || [];
        return {session, messages, sessionId: value(session.sessionId),
            channelId: session.claudeChannelId || '', pageId: session.internalId,
            lastUserId: [...messages].reverse().find(m => m.type === 'user' && !m.parentToolUseId)?.uuid || '',
            busy: !!value(session.busy), loading: !!value(session.isLoading)};
    };
    connection.petOriginHandler = async request => {
        const found = inspect(request);
        if (!found.session) return found;
        const {session, messages, ...identity} = found;
        if (request.type === 'pet_origin_probe') return reply('prepared', '原页面后台通道已连接', identity);
        if (receipts.has(request.requestId)) return receipts.get(request.requestId);
        if (!Number.isFinite(request.expiresAt) || Date.now() > request.expiresAt)
            return reply('retry', '后台请求已过期，未发送');
        if (identity.pageId !== request.pageId || identity.lastUserId !== request.lastUserId)
            return reply('cancelled', '原页面或最后一条用户消息已变化');
        if (identity.busy || identity.loading || value(session.loadFailed) || value(session.pendingInput) ||
            value(session.permissionRequests)?.length || value(session.userDialogRequests)?.length ||
            value(session.speechToTextActive))
            return reply('retry', '原会话正在运行、加载或等待操作');
        if (!session.showsAssistantReplies() || value(session.isRemote) || value(session.archived))
            return reply('retry', '会话尚未完整恢复，不能保证沿用原 session');
        const fields = [...doc.querySelectorAll('[role="textbox"][aria-label="Message input"]')];
        if (fields.length !== 1 || fields.some(f => (f.textContent || '').trim()) ||
            doc.querySelector('[class*="attachedFilesContainer"]'))
            return reply('retry', '原页面有草稿、附件或输入区尚未就绪');
        if (typeof request.text !== 'string' || request.text.length > 4096 ||
            !request.text.includes(`[Claude Pet wake:${request.requestId}]`))
            return reply('retry', '无效的唤醒请求');
        if (messages.some(m => textOf(m).includes(`[Claude Pet wake:${request.requestId}]`)))
            return reply('uncertain', '原页面已有该消息，请核对回执');
        // Mark before awaiting: duplicate requests cannot start a second turn.
        receipts.set(request.requestId, reply('uncertain', '正在等待原页面回执'));
        try {
            await session.send(request.text, [], false, undefined,
                {expandMentions: false, cancelParkedDialogs: false});
            const inserted = (value(session.messages) || []).find(m => m.type === 'user' &&
                textOf(m).includes(`[Claude Pet wake:${request.requestId}]`));
            const result = value(session.sessionId) === request.sessionId && inserted
                ? reply('submitted', '原页面已收到消息', {...identity,
                    channelId: session.claudeChannelId, messageId: inserted.uuid, pageReceived: true})
                : reply('uncertain', '发送后页面会话或消息回执不一致');
            receipts.set(request.requestId, result);
            return result;
        } catch (error) {
            return reply('uncertain', '原页面发送异常：' + String(error).slice(0, 140));
        }
    };
}
if (typeof module !== 'undefined') module.exports = {installPetOriginPage};
