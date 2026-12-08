import { api, apiBlob } from '../api.js';
import { $, actions, attr, avatar, esc, toast } from '../ui.js';
import { chatFriendCardMarkup, filterAndSortPeople } from '../social.js';

export function mount(root, ctx) {
  let friends = [], friendsLoaded = false, open = null, msgs = [], call = null, callStarting = false;
  let pendingInvite = null, queuedInvite = null, threadLoading = false;
  let threadError = '', friendsError = '', callNotice = '', disposed = false;
  const offs = [];
  const attachmentUrls = new Map();
  const friendAvatarUrls = new Set();

  function clearAttachmentUrls() {
    attachmentUrls.forEach(url => URL.revokeObjectURL(url));
    attachmentUrls.clear();
  }

  async function loadFriendAvatar(friend) {
    if (!friend.user.avatar_url || friend.user.avatarObjectUrl) return;
    try {
      const blob = await apiBlob(`/users/${friend.user.id}/avatar`);
      if (disposed) return;
      const url = URL.createObjectURL(blob);
      friend.user.avatarObjectUrl = url;
      friendAvatarUrls.add(url);
      if (open && open.friendship_id === friend.friendship_id) {
        const slot = $('#chat-avatar', root);
        if (slot) slot.innerHTML = avatar(friend.user.name, 48, url);
      }
    } catch (error) { toast(error.message); }
  }

  function messageContent(message) {
    if (message.kind === 'location' && Number.isFinite(message.latitude) && Number.isFinite(message.longitude)) {
      const coordinates = `${message.latitude.toFixed(5)}, ${message.longitude.toFixed(5)}`;
      const mapUrl = `https://maps.google.com/?q=${encodeURIComponent(`${message.latitude},${message.longitude}`)}`;
      return `<span class="location-share">One-time location: <a href="${attr(mapUrl)}" target="_blank" rel="noopener noreferrer">${esc(coordinates)} <span class="sr-only">(opens map in a new tab)</span></a></span>`;
    }
    if (message.kind === 'attachment' && message.attachment) {
      const file = message.attachment;
      const objectUrl = attachmentUrls.get(file.id);
      if (!objectUrl) {
        const action = file.content_type.startsWith('image/') ? 'View photo' : 'Download file';
        return `<button type="button" class="chat-file-button" data-act="load-attachment" data-id="${file.id}" aria-label="${action}: ${attr(file.filename)}">${action}: ${esc(file.filename)}</button>`;
      }
      if (file.content_type.startsWith('image/')) {
        return `<a class="chat-photo-link" href="${attr(objectUrl)}" target="_blank" rel="noopener noreferrer"><img class="chat-photo" src="${attr(objectUrl)}" alt="${attr(file.filename)}"></a><a href="${attr(objectUrl)}" download="${attr(file.filename)}">Download ${esc(file.filename)}</a>`;
      }
      return `<a href="${attr(objectUrl)}" download="${attr(file.filename)}">Download ${esc(file.filename)}</a>`;
    }
    return esc(message.text);
  }

  function paint() {
    const box = $('#msgs', root);
    if (!box) return;
    box.innerHTML = msgs.length
      ? msgs.map(m => `<div class="bub ${m.sender_id === ctx.user.id ? 'me' : ''}">${messageContent(m)}</div>`).join('')
      : threadLoading ? '<div class="meta">Loading messages\u2026</div>'
        : threadError ? `<div class="empty" role="alert">${esc(threadError)}<br><button data-act="retry-thread">Try again</button></div>`
          : '<div class="empty">No messages yet. Send a hello to get things started.</div>';
    box.scrollTop = box.scrollHeight;
  }

  async function loadThread() {
    const friendshipId = open && open.friendship_id;
    if (!friendshipId) return;
    const last = msgs.length ? msgs[msgs.length - 1].id : 0;
    threadLoading = true;
    threadError = '';
    paint();
    try {
      const fresh = await api(`/chats/${friendshipId}/messages?after=${last}`);
      if (!open || open.friendship_id !== friendshipId) return;
      msgs = msgs.concat(fresh.filter(m => !msgs.some(x => x.id === m.id)));
    } catch (e) {
      if (!open || open.friendship_id !== friendshipId) return;
      threadError = 'Could not load messages. Check your connection and try again.';
      throw e;
    } finally {
      if (open && open.friendship_id === friendshipId) {
        threadLoading = false;
        paint();
      }
    }
  }

  function renderFriendList() {
    const list = $('#chat-list', root);
    if (!list) return;
    const matches = filterAndSortPeople(friends, $('#chat-search', root).value);
    $('#chat-count', root).textContent = String(matches.length);
    list.innerHTML = !friendsLoaded
      ? '<div class="empty">Loading your chats\u2026</div>'
      : friendsError
        ? `<div class="empty" role="alert">${esc(friendsError)}<br><button type="button" data-act="retry-friends">Try again</button></div>`
      : matches.length
      ? matches.map(friend => chatFriendCardMarkup(friend, open && open.friendship_id === friend.friendship_id)).join('')
      : friends.length
        ? '<div class="empty">No conversations match that search.</div>'
        : '<div class="empty"><b>No chats yet</b><br>Add a friend to start a private conversation.</div>';
  }

  function markSelectedFriend() {
    const selectedId = open && open.friendship_id;
    root.querySelectorAll('.chat-friend-card[data-chat-id]').forEach(card => {
      card.setAttribute('aria-current', String(Number(card.dataset.chatId) === selectedId));
    });
  }

  function renderWorkspace() {
    root.innerHTML = `<div class="social-page chat-workspace">
      <aside class="chat-sidebar" aria-label="People and conversations">
        <header class="chat-sidebar-head">
          <div class="chat-brandmark" aria-hidden="true">p</div>
          <div class="grow"><p class="chat-eyebrow">Promise Keeper</p><h1>Conversations</h1></div>
          <span class="chat-private-label"><span aria-hidden="true"></span>Private</span>
        </header>
        <div class="chat-search-wrap">
          <label class="sr-only" for="chat-search">Search friends to chat with</label>
          <input id="chat-search" type="search" placeholder="Search people" autocomplete="off" aria-controls="chat-list">
        </div>
        <div class="chat-list-heading">
          <div><h2>Your people</h2><p>Private conversations with friends</p></div>
          <span id="chat-count" class="social-count" aria-label="Matching friends">0</span>
        </div>
        <div id="chat-list" class="chat-people-list" aria-live="polite"></div>
        <footer class="chat-sidebar-footer">
          <button type="button" class="find-friends-link" data-act="find-friends"><span aria-hidden="true">＋</span> Find friends</button>
        </footer>
      </aside>
      <section id="chat-detail" class="chat-detail" aria-label="Selected conversation"></section>
    </div>`;
    renderFriendList();
    renderConversation();
    if (call) callPanel();
  }

  function list() {
    clearAttachmentUrls();
    open = null; msgs = [];
    markSelectedFriend();
    renderConversation();
  }

  function renderConversation() {
    const detail = $('#chat-detail', root);
    if (!detail) return;
    if (!open) {
      detail.innerHTML = `<div class="chat-welcome">
        <div class="chat-welcome-mark" aria-hidden="true"><span></span><span></span><span></span></div>
        <p class="chat-eyebrow">A little more present, together</p>
        <h2>Make room for a good conversation.</h2>
        <p>Choose someone from your people to send a message, share a photo, or start a one-to-one call.</p>
        <div class="chat-welcome-note"><span aria-hidden="true">⌁</span><span>Private conversations are only shared between you and your friend.</span></div>
      </div>`;
      return;
    }
    const f = open;
    detail.innerHTML = `<section class="chat-thread">
      <header class="chat-header">
        <button class="back-link" data-act="back" aria-label="Back to all chats"><span aria-hidden="true">←</span><span>Chats</span></button>
        <div class="chat-contact">
          <div id="chat-avatar">${avatar(f.user.name, 48, f.user.avatarObjectUrl)}</div>
          <div class="grow"><h1>${esc(f.user.name)}</h1><div class="meta">@${esc(f.user.username)}${f.user.status ? ` · ${esc(f.user.status)}` : ''}</div></div>
        </div>
        <div class="chat-actions" aria-label="Call actions">
          <button type="button" data-act="call-audio" title="Start voice call with ${attr(f.user.name)}" aria-label="Start voice call with ${attr(f.user.name)}"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.8 19.8 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.12 4.2 2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.12.9.34 1.78.65 2.62a2 2 0 0 1-.45 2.11L8.04 9.73a16 16 0 0 0 6 6l1.28-1.27a2 2 0 0 1 2.11-.45c.84.31 1.72.53 2.62.65a2 2 0 0 1 1.95 2.26Z"/></svg></button>
          <button type="button" data-act="call-video" title="Start video call with ${attr(f.user.name)}" aria-label="Start video call with ${attr(f.user.name)}"><svg aria-hidden="true" viewBox="0 0 24 24"><rect x="3" y="6" width="12" height="12" rx="2"/><path d="m15 10 6-3v10l-6-3z"/></svg></button>
        </div>
      </header>
      <div id="call-notice" class="call-notice" role="status" aria-live="polite">${esc(callNotice)}</div>
      <div id="msgs" class="chat-log" role="log" aria-label="Conversation with ${esc(f.user.name)}" aria-live="polite" aria-relevant="additions text"></div>
      <form class="chat-compose" id="chat-compose" aria-label="Send a message">
        <label class="sr-only" for="ci">Message ${esc(f.user.name)}</label>
        <input id="ci" maxlength="1000" placeholder="Write a message…" autocomplete="off">
        <button class="go" type="submit" data-act="send" aria-label="Send message"><span>Send</span><span aria-hidden="true">↗</span></button>
      </form>
      <div class="chat-share-actions" aria-label="Share with ${attr(f.user.name)}">
        <button type="button" data-act="choose-file" title="Share a photo or file"><span aria-hidden="true">＋</span> Photo or file</button>
        <input id="chat-file" class="sr-only" type="file" accept="image/jpeg,image/png,image/gif,image/webp,application/pdf,text/plain" aria-label="Choose a photo or file to share">
        <button type="button" data-act="share-location" title="Share your current location once"><span aria-hidden="true">⌖</span> Share one-time location</button>
      </div>
    </section>`;
    paint();
  }

  function thread(f) {
    clearAttachmentUrls();
    open = f; msgs = []; threadError = ''; callNotice = '';
    markSelectedFriend();
    renderConversation();
    loadThread().catch(e => toast(e.message));
    loadFriendAvatar(f);
    if (call) callPanel();
  }

  async function loadFriends() {
    friendsLoaded = false;
    friendsError = '';
    renderFriendList();
    try {
      friends = await api('/friends');
      friendsLoaded = true;
      renderFriendList();
      const initial = friends.find(friend => friend.friendship_id === ctx.friendshipId);
      if (initial) thread(initial);
      else { renderFriendList(); renderConversation(); }
      const invite = queuedInvite || ctx.incomingCallInvite;
      queuedInvite = null;
      if (invite) showIncoming(invite);
    } catch {
      friendsLoaded = true;
      friendsError = 'Could not load your chats. Check your connection and try again.';
      const invite = queuedInvite || ctx.incomingCallInvite;
      queuedInvite = null;
      if (invite) ctx.sendSocket({ type: 'call_decline', friendship_id: invite.friendship_id, mode: invite.mode });
      renderFriendList();
      list();
    }
  }

  function setCallNotice(message) {
    callNotice = message;
    const notice = $('#call-notice', root);
    if (notice) notice.textContent = message;
  }

  function callPanel() {
    if (!call) return;
    const old = $('#call-panel', root);
    if (old) old.remove();
    const name = call.friend ? call.friend.name : 'Friend';
    root.insertAdjacentHTML('beforeend', `<section id="call-panel" class="call-panel" role="region" aria-label="${call.mode === 'video' ? 'Video' : 'Voice'} call">
      <div class="call-panel-head"><div><div class="call-name">${call.mode === 'video' ? 'Video' : 'Voice'} call with ${esc(name)}</div><span id="call-state" role="status" aria-live="polite">${esc(call.status)}</span>${call.warning ? `<span class="call-warning">${esc(call.warning)}</span>` : ''}</div>
        <button class="call-end" data-act="hangup" aria-label="End call">End call</button></div>
      ${call.mode === 'video'
        ? `<div class="call-video-stage"><video id="remote-video" autoplay playsinline aria-label="Video from ${esc(name)}"></video>
          <video id="local-video" autoplay muted playsinline aria-label="Your camera preview"></video></div>`
        : `<div class="call-voice-stage">${avatar(name, 104, open && open.user.avatarObjectUrl)}<span>${esc(name)}</span></div>`}
      <audio id="remote-audio" autoplay ${call.mode === 'video' ? 'muted' : ''}></audio>
    </section>`);
    const localVideo = $('#local-video', root), remoteVideo = $('#remote-video', root);
    if (localVideo) {
      localVideo.srcObject = call.local;
      localVideo.play().catch(() => {});
    }
    if (remoteVideo && call.remote) {
      remoteVideo.srcObject = call.remote;
      remoteVideo.play().catch(() => setCallNotice('Your browser blocked remote video playback. Use the video play control or allow media playback for this site.'));
    }
    const audio = $('#remote-audio', root);
    if (audio && call.remote) {
      audio.srcObject = call.remote;
      audio.play().catch(() => setCallNotice('Your browser blocked remote audio playback. Allow audio playback for this site and try again.'));
    }
  }

  function sendCallEvent(event) {
    if (!ctx.sendSocket(event)) {
      throw new Error('The call signaling connection is unavailable. Check your connection and try the call again.');
    }
  }

  function failedConnectionMessage() {
    return call && call.turnConfigured
      ? 'Could not establish the call. Check your network and TURN service settings.'
      : 'Could not establish a direct call. Check your network; restrictive networks may require TURN. STUN-only calls work when network conditions allow.';
  }

  function failCall(message) {
    if (!call) return;
    endCall();
    setCallNotice(message);
    toast(message);
  }

  async function createCall(friendshipId, mode, role) {
    if (!ctx.isSocketOpen()) {
      const error = new Error('The call signaling connection is unavailable. Check your connection and try the call again.');
      setCallNotice(error.message);
      throw error;
    }
    if (!navigator.mediaDevices || !window.RTCPeerConnection) {
      const error = new Error('Calls need a supported browser and a secure HTTPS connection.');
      setCallNotice(error.message);
      throw error;
    }
    setCallNotice(`Allow microphone${mode === 'video' ? ' and camera' : ''} access to start your call.`);
    let local, peer;
    try {
      const { ice_servers, warning = '' } = await api('/calls/config');
      if (disposed) throw new Error('The call was canceled because you left the chat.');
      local = await navigator.mediaDevices.getUserMedia({ audio: true, video: mode === 'video' });
      if (disposed) throw new Error('The call was canceled because you left the chat.');
      if (!ctx.isSocketOpen()) throw new Error('The call signaling connection is unavailable. Check your connection and try the call again.');
      peer = new RTCPeerConnection({ iceServers: ice_servers });
      call = {
        friendship_id: friendshipId, mode, role, local, peer, remote: new MediaStream(), candidates: [],
        status: role === 'caller' ? 'Calling\u2026 Waiting for your friend.' : 'Connecting your call.',
        friend: friends.find(f => f.friendship_id === friendshipId)?.user,
        warning, turnConfigured: ice_servers.some(server =>
          (Array.isArray(server.urls) ? server.urls : [server.urls]).some(url => url.startsWith('turn:') || url.startsWith('turns:')))
      };
      local.getTracks().forEach(track => peer.addTrack(track, local));
      peer.ontrack = event => {
        if (!call || call.peer !== peer) return;
        const stream = event.streams[0];
        if (stream) stream.getTracks().forEach(track => call && call.remote.addTrack(track));
        else if (call) call.remote.addTrack(event.track);
        callPanel();
      };
      peer.onicecandidate = event => {
        if (!event.candidate || !call || call.peer !== peer) return;
        try {
          sendCallEvent({ type: 'call_signal', friendship_id: friendshipId, signal: { type: 'candidate', candidate: event.candidate } });
        } catch (error) { failCall(error.message); }
      };
      peer.onconnectionstatechange = () => {
        if (!call || call.peer !== peer) return;
        const status = {
          new: 'Setting up your connection\u2026',
          connecting: 'Connecting\u2026',
          connected: 'Connected',
          disconnected: 'Connection interrupted. Reconnecting\u2026',
          failed: failedConnectionMessage(),
          closed: 'Call ended.'
        }[peer.connectionState] || 'Connecting\u2026';
        call.status = status;
        const state = $('#call-state', root);
        if (state) state.textContent = status;
        if (peer.connectionState === 'failed') {
          failCall(status);
        } else if (peer.connectionState === 'closed') endCall(false);
      };
      callPanel();
      setCallNotice(warning);
      return call;
    } catch (error) {
      if (peer) peer.close();
      if (local) local.getTracks().forEach(track => track.stop());
      const message = error.name === 'NotAllowedError' || error.name === 'PermissionDeniedError'
        ? `Microphone${mode === 'video' ? ' and camera' : ''} access was blocked. Allow access in your browser settings and try again.`
        : error.name === 'NotFoundError'
          ? `No microphone${mode === 'video' ? ' or camera' : ''} was found. Connect a device and try again.`
          : error.name === 'NotReadableError'
            ? `The microphone${mode === 'video' ? ' or camera' : ''} is unavailable or already in use. Close other apps using it and try again.`
            : error.message || 'Could not start the call. Try again.';
      call = null;
      setCallNotice(message);
      throw error;
    }
  }

  async function sendOffer() {
    if (!call) return;
    const activeCall = call;
    try {
      const offer = await activeCall.peer.createOffer();
      if (call !== activeCall) return;
      await activeCall.peer.setLocalDescription(offer);
      if (call !== activeCall) return;
      sendCallEvent({ type: 'call_signal', friendship_id: activeCall.friendship_id, signal: { type: 'offer', sdp: offer.sdp } });
    } catch (error) {
      if (call === activeCall) throw error;
    }
  }

  async function applyPendingCandidates(activeCall) {
    if (call !== activeCall || !activeCall.peer.remoteDescription) return;
    for (const candidate of activeCall.candidates.splice(0)) {
      await activeCall.peer.addIceCandidate(candidate);
      if (call !== activeCall) return;
    }
  }

  async function receiveSignal(event) {
    const activeCall = call;
    if (!activeCall || activeCall.friendship_id !== event.friendship_id) return;
    const signal = event.signal;
    try {
      if (signal.type === 'offer' && activeCall.role === 'receiver') {
        await activeCall.peer.setRemoteDescription({ type: 'offer', sdp: signal.sdp });
        if (call !== activeCall) return;
        await applyPendingCandidates(activeCall);
        if (call !== activeCall) return;
        const answer = await activeCall.peer.createAnswer();
        if (call !== activeCall) return;
        await activeCall.peer.setLocalDescription(answer);
        if (call !== activeCall) return;
        sendCallEvent({ type: 'call_signal', friendship_id: activeCall.friendship_id, signal: { type: 'answer', sdp: answer.sdp } });
      } else if (signal.type === 'answer' && activeCall.role === 'caller') {
        await activeCall.peer.setRemoteDescription({ type: 'answer', sdp: signal.sdp });
        if (call === activeCall) await applyPendingCandidates(activeCall);
      } else if (signal.type === 'candidate' && signal.candidate) {
        const candidate = new RTCIceCandidate(signal.candidate);
        if (activeCall.peer.remoteDescription) await activeCall.peer.addIceCandidate(candidate);
        else activeCall.candidates.push(candidate);
      }
    } catch (error) {
      if (call === activeCall) throw error;
    }
  }

  function endCall(notify = true) {
    if (!call) return;
    const current = call;
    call = null;
    const delivered = !notify || ctx.sendSocket({ type: 'call_end', friendship_id: current.friendship_id, mode: current.mode });
    current.peer.close();
    current.local.getTracks().forEach(track => track.stop());
    $('#call-panel', root)?.remove();
    if (notify) setCallNotice(delivered ? 'Call ended.' : 'Call ended on this device, but the signaling connection is unavailable.');
  }

  function showIncoming(event) {
    if (!friendsLoaded) {
      queuedInvite = event;
      return;
    }
    const friend = friends.find(f => f.friendship_id === event.friendship_id && f.user.id === event.from_id);
    if (!friend || call || callStarting || pendingInvite) {
      ctx.sendSocket({ type: 'call_decline', friendship_id: event.friendship_id, mode: event.mode });
      return;
    }
    pendingInvite = event;
    root.insertAdjacentHTML('afterbegin', `<section id="call-invite" class="call-invite" role="alert">
      <div class="person-main">${avatar(friend.user.name)}<div><b>Incoming ${event.mode} call</b><div class="meta">From ${esc(friend.user.name)}</div></div></div>
      <div class="act"><button class="keep" data-act="accept-call">Accept call</button><button data-act="decline-call">Decline</button></div></section>`);
  }

  offs.push(ctx.bus.on('message', ({ message }) => {
    if (open && message.friendship_id === open.friendship_id && !msgs.some(m => m.id === message.id)) { msgs.push(message); paint(); }
    else if (message.sender_id !== ctx.user.id && !open) toast('New message');
  }));
  offs.push(ctx.bus.on('socket-open', () => { if (open) loadThread().catch(() => {}); }));
  offs.push(ctx.bus.on('socket-close', () => {
    if (call && call.peer.connectionState !== 'connected') {
      failCall('The call signaling connection was lost before the call connected. Check your connection and try again.');
    }
  }));
  offs.push(ctx.bus.on('call_invite', event => showIncoming(event)));
  offs.push(ctx.bus.on('call_accept', event => {
    if (call && call.role === 'caller' && call.friendship_id === event.friendship_id) {
      call.status = 'Accepted. Connecting\u2026';
      callPanel();
      sendOffer().catch(error => failCall(error.message));
    }
  }));
  offs.push(ctx.bus.on('call_decline', event => {
    if (call && call.friendship_id === event.friendship_id) { setCallNotice('Your friend declined the call.'); toast('Call declined'); endCall(false); }
  }));
  offs.push(ctx.bus.on('call_signal', event => receiveSignal(event).catch(error => failCall(error.message))));
  offs.push(ctx.bus.on('call_error', event => {
    if (call && call.friendship_id === event.friendship_id) failCall(event.message || 'The call could not be delivered.');
  }));
  offs.push(ctx.bus.on('call_end', event => {
    if (call && call.friendship_id === event.friendship_id) { setCallNotice('Your friend ended the call.'); toast('Call ended'); endCall(false); }
  }));

  root.addEventListener('input', e => { if (e.target.id === 'chat-search') renderFriendList(); });
  root.addEventListener('submit', e => {
    if (e.target.id === 'chat-compose') e.preventDefault();
  });
  root.addEventListener('change', async e => {
    if (e.target.id !== 'chat-file') return;
    const file = e.target.files && e.target.files[0];
    const friendshipId = open && open.friendship_id;
    e.target.value = '';
    if (!file || !friendshipId) return;
    try {
      const message = await api(`/chats/${friendshipId}/attachments`, {
        method: 'POST',
        body: file,
        contentType: file.type,
        headers: { 'X-File-Name': encodeURIComponent(file.name) }
      });
      if (!open || open.friendship_id !== friendshipId) return;
      if (!msgs.some(x => x.id === message.id)) msgs.push(message);
      paint();
      toast('File shared with this conversation.');
    } catch (error) { toast(error.message); }
  });
  root.addEventListener('click', e => {
    const card = e.target.closest('.chat-friend-card[data-chat-id]');
    if (!card || !root.contains(card) || e.target.closest('button, a, input, select, textarea, [contenteditable="true"]')) return;
    const friend = friends.find(f => f.friendship_id === Number(card.dataset.chatId));
    if (friend) thread(friend);
  });
  root.addEventListener('keydown', e => {
    if (e.key === 'Enter' && e.target.id === 'ci') { e.preventDefault(); root.querySelector('[data-act="send"]').click(); return; }
    const card = e.target.closest('.chat-friend-card[data-chat-id]');
    if (!card || e.target !== card || (e.key !== 'Enter' && e.key !== ' ')) return;
    e.preventDefault();
    const friend = friends.find(f => f.friendship_id === Number(card.dataset.chatId));
    if (friend) thread(friend);
  });
  actions(root, async (act, b) => {
    if (act === 'back') return list();
    if (act === 'find-friends') { ctx.bus.emit('open-friends'); return; }
    if (act === 'retry-friends') return loadFriends();
    if (act === 'call-audio' || act === 'call-video') {
      if (call || callStarting) return toast('Finish the current call first.');
      const mode = act === 'call-video' ? 'video' : 'audio';
      callStarting = true;
      try {
        await createCall(open.friendship_id, mode, 'caller');
        sendCallEvent({ type: 'call_invite', friendship_id: open.friendship_id, mode });
      } catch (error) {
        if (call) failCall(error.message);
        throw error;
      } finally { callStarting = false; }
      return;
    }
    if (act === 'accept-call' && pendingInvite) {
      const invite = pendingInvite;
      pendingInvite = null;
      $('#call-invite', root)?.remove();
      callStarting = true;
      try {
        await createCall(invite.friendship_id, invite.mode, 'receiver');
        sendCallEvent({ type: 'call_accept', friendship_id: invite.friendship_id, mode: invite.mode });
      } catch (error) {
        if (call) failCall(error.message);
        else ctx.sendSocket({ type: 'call_decline', friendship_id: invite.friendship_id, mode: invite.mode });
        throw error;
      } finally { callStarting = false; }
      return;
    }
    if (act === 'decline-call' && pendingInvite) {
      sendCallEvent({ type: 'call_decline', friendship_id: pendingInvite.friendship_id, mode: pendingInvite.mode });
      pendingInvite = null;
      $('#call-invite', root)?.remove();
      return;
    }
    if (act === 'hangup') return endCall();
    if (act === 'retry-thread') return loadThread();
    if (act === 'choose-file') { $('#chat-file', root)?.click(); return; }
    if (act === 'load-attachment') {
      if (!open) return;
      const message = msgs.find(m => m.attachment && m.attachment.id === Number(b.dataset.id));
      if (!message) return;
      const friendshipId = open.friendship_id;
      const url = `/chats/${friendshipId}/attachments/${message.attachment.id}`;
      const blob = await apiBlob(url);
      if (!open || open.friendship_id !== friendshipId || !msgs.some(m => m.id === message.id)) return;
      attachmentUrls.set(message.attachment.id, URL.createObjectURL(blob));
      return paint();
    }
    if (act === 'share-location') {
      if (!open) return;
      if (!navigator.geolocation) return toast('Location sharing is not available in this browser.');
      const friendshipId = open.friendship_id;
      const position = await new Promise((resolve, reject) => navigator.geolocation.getCurrentPosition(
        resolve,
        error => reject(new Error(error.code === 1 ? 'Allow location access to share your location once.' : 'Could not get your location. Try again.')),
        { enableHighAccuracy: true, maximumAge: 0, timeout: 15000 }
      ));
      if (!open || open.friendship_id !== friendshipId) return;
      const message = await api(`/chats/${friendshipId}/location`, {
        method: 'POST',
        body: { latitude: position.coords.latitude, longitude: position.coords.longitude }
      });
      if (!msgs.some(x => x.id === message.id)) msgs.push(message);
      paint();
      toast('One-time location shared with this conversation.');
      return;
    }
    if (act === 'send') {
      const input = $('#ci', root), text = input.value.trim();
      if (!text || !open) return;
      const friendshipId = open.friendship_id;
      const m = await api(`/chats/${friendshipId}/messages`, { method: 'POST', body: { text } });
      if (!open || open.friendship_id !== friendshipId) return;
      input.value = '';
      if (!msgs.some(x => x.id === m.id)) { msgs.push(m); paint(); }
    }
  });

  renderWorkspace();
  loadFriends();
  return () => {
    disposed = true;
    clearAttachmentUrls();
    friendAvatarUrls.forEach(url => URL.revokeObjectURL(url));
    endCall();
    offs.forEach(off => off());
  };
}
