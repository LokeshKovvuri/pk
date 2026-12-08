import { api } from '../api.js';
import { $, actions, avatar, esc, toast } from '../ui.js';

export function mount(root, ctx) {
  let friends = [], open = null, msgs = [], call = null, pendingInvite = null;
  const offs = [];

  function paint() {
    const box = $('#msgs', root);
    if (!box) return;
    box.innerHTML = msgs.length ? msgs.map(m => `<div class="bub ${m.sender_id === ctx.user.id ? 'me' : ''}">${esc(m.text)}</div>`).join('') : '<div class="meta">Say hello.</div>';
    box.scrollTop = box.scrollHeight;
  }

  async function loadThread() {
    const last = msgs.length ? msgs[msgs.length - 1].id : 0;
    const fresh = await api(`/chats/${open.friendship_id}/messages?after=${last}`);
    msgs = msgs.concat(fresh.filter(m => !msgs.some(x => x.id === m.id)));
    paint();
  }

  function list() {
    open = null; msgs = [];
    root.innerHTML = friends.length
      ? friends.map(f => `<div class="p"><div class="b" style="align-items:center;gap:12px">${avatar(f.user.name)}<div class="grow"><div class="t">${esc(f.user.name)}</div><div class="meta">@${esc(f.user.username)}${f.user.status ? ' \u00b7 ' + esc(f.user.status) : ''}</div></div></div>
        <div class="act"><button class="keep" data-act="open" data-id="${f.friendship_id}">Chat</button></div></div>`).join('')
      : '<div class="empty">Add a friend first, then you can chat.</div>';
  }

  function thread(f) {
    open = f; msgs = [];
    root.innerHTML = `<button class="wide" data-act="back" style="margin:0 0 10px">Back</button>
      <div class="group" style="margin-top:0">${esc(f.user.name)} @${esc(f.user.username)}${f.user.status ? ' \u00b7 ' + esc(f.user.status) : ''}</div>
      <div id="msgs" class="person"></div>
      <div class="act"><button data-act="call-audio">Voice call</button><button data-act="call-video">Video call</button></div>
      <div class="row"><input id="ci" maxlength="1000" placeholder="Message" autocomplete="off" style="flex:3"><button class="go" data-act="send" style="flex:1">Send</button></div>`;
    paint();
    loadThread().catch(e => toast(e.message));
  }

  function callPanel() {
    if (!call) return;
    const old = $('#call-panel', root);
    if (old) old.remove();
    root.insertAdjacentHTML('beforeend', `<div id="call-panel" class="p">
      <div class="rl"><b>${call.mode === 'video' ? 'Video' : 'Voice'} call</b><span id="call-state">Connecting\u2026</span></div>
      <video id="remote-video" autoplay playsinline ${call.mode === 'video' ? '' : 'hidden'} style="width:100%;max-height:40vh;background:#000;border-radius:14px"></video>
      <audio id="remote-audio" autoplay></audio>
      <video id="local-video" autoplay muted playsinline ${call.mode === 'video' ? '' : 'hidden'} style="width:42%;max-height:18vh;background:#000;border-radius:14px"></video>
      <button class="wide del" data-act="hangup">End call</button></div>`);
    const localVideo = $('#local-video', root), remoteVideo = $('#remote-video', root);
    if (localVideo) localVideo.srcObject = call.local;
    if (remoteVideo && call.remote) remoteVideo.srcObject = call.remote;
    const audio = $('#remote-audio', root);
    if (audio && call.remote) audio.srcObject = call.remote;
  }

  async function createCall(friendshipId, mode, role) {
    if (!navigator.mediaDevices || !window.RTCPeerConnection) throw new Error('Voice and video calls need a supported browser and a secure HTTPS connection.');
    const { ice_servers } = await api('/calls/config');
    const local = await navigator.mediaDevices.getUserMedia({ audio: true, video: mode === 'video' });
    const peer = new RTCPeerConnection({ iceServers: ice_servers });
    call = { friendship_id: friendshipId, mode, role, local, peer, remote: new MediaStream(), candidates: [] };
    local.getTracks().forEach(track => peer.addTrack(track, local));
    peer.ontrack = event => {
      event.streams[0].getTracks().forEach(track => call && call.remote.addTrack(track));
      callPanel();
    };
    peer.onicecandidate = event => {
      if (event.candidate && call) ctx.sendSocket({ type: 'call_signal', friendship_id: friendshipId, signal: { type: 'candidate', candidate: event.candidate } });
    };
    peer.onconnectionstatechange = () => {
      const state = $('#call-state', root);
      if (state && call) state.textContent = peer.connectionState;
      if (peer.connectionState === 'failed' || peer.connectionState === 'closed') endCall(false);
    };
    callPanel();
    return call;
  }

  async function sendOffer() {
    const offer = await call.peer.createOffer();
    await call.peer.setLocalDescription(offer);
    ctx.sendSocket({ type: 'call_signal', friendship_id: call.friendship_id, signal: { type: 'offer', sdp: offer.sdp } });
  }

  async function applyPendingCandidates() {
    if (!call || !call.peer.remoteDescription) return;
    for (const candidate of call.candidates.splice(0)) await call.peer.addIceCandidate(candidate);
  }

  async function receiveSignal(event) {
    if (!call || call.friendship_id !== event.friendship_id) return;
    const signal = event.signal;
    if (signal.type === 'offer' && call.role === 'receiver') {
      await call.peer.setRemoteDescription({ type: 'offer', sdp: signal.sdp });
      await applyPendingCandidates();
      const answer = await call.peer.createAnswer();
      await call.peer.setLocalDescription(answer);
      ctx.sendSocket({ type: 'call_signal', friendship_id: call.friendship_id, signal: { type: 'answer', sdp: answer.sdp } });
    } else if (signal.type === 'answer' && call.role === 'caller') {
      await call.peer.setRemoteDescription({ type: 'answer', sdp: signal.sdp });
      await applyPendingCandidates();
    } else if (signal.type === 'candidate' && signal.candidate) {
      const candidate = new RTCIceCandidate(signal.candidate);
      if (call.peer.remoteDescription) await call.peer.addIceCandidate(candidate);
      else call.candidates.push(candidate);
    }
  }

  function endCall(notify = true) {
    if (!call) return;
    const current = call;
    call = null;
    if (notify) ctx.sendSocket({ type: 'call_end', friendship_id: current.friendship_id, mode: current.mode });
    current.peer.close();
    current.local.getTracks().forEach(track => track.stop());
    $('#call-panel', root)?.remove();
  }

  function showIncoming(event) {
    const friend = friends.find(f => f.friendship_id === event.friendship_id && f.user.id === event.from_id);
    if (!friend || call || pendingInvite) {
      ctx.sendSocket({ type: 'call_decline', friendship_id: event.friendship_id, mode: event.mode });
      return;
    }
    pendingInvite = event;
    root.insertAdjacentHTML('afterbegin', `<div id="call-invite" class="p"><b>Incoming ${event.mode} call from ${esc(friend.user.name)}</b>
      <div class="act"><button class="keep" data-act="accept-call">Accept</button><button data-act="decline-call">Decline</button></div></div>`);
  }

  offs.push(ctx.bus.on('message', ({ message }) => {
    if (open && message.friendship_id === open.friendship_id && !msgs.some(m => m.id === message.id)) { msgs.push(message); paint(); }
    else if (message.sender_id !== ctx.user.id && !open) toast('New message');
  }));
  offs.push(ctx.bus.on('socket-open', () => { if (open) loadThread().catch(() => {}); }));
  offs.push(ctx.bus.on('call_invite', event => showIncoming(event)));
  offs.push(ctx.bus.on('call_accept', event => {
    if (call && call.role === 'caller' && call.friendship_id === event.friendship_id) sendOffer().catch(error => toast(error.message));
  }));
  offs.push(ctx.bus.on('call_decline', event => {
    if (call && call.friendship_id === event.friendship_id) { toast('Call declined'); endCall(false); }
  }));
  offs.push(ctx.bus.on('call_signal', event => receiveSignal(event).catch(error => { toast(error.message); endCall(); })));
  offs.push(ctx.bus.on('call_end', event => {
    if (call && call.friendship_id === event.friendship_id) { toast('Call ended'); endCall(false); }
  }));

  root.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.id === 'ci') { e.preventDefault(); root.querySelector('[data-act="send"]').click(); } });
  actions(root, async (act, b) => {
    if (act === 'open') return thread(friends.find(f => f.friendship_id === +b.dataset.id));
    if (act === 'back') return list();
    if (act === 'call-audio' || act === 'call-video') {
      if (call) return toast('Finish the current call first.');
      const mode = act === 'call-video' ? 'video' : 'audio';
      await createCall(open.friendship_id, mode, 'caller');
      ctx.sendSocket({ type: 'call_invite', friendship_id: open.friendship_id, mode });
      return;
    }
    if (act === 'accept-call' && pendingInvite) {
      const invite = pendingInvite;
      pendingInvite = null;
      $('#call-invite', root)?.remove();
      await createCall(invite.friendship_id, invite.mode, 'receiver');
      ctx.sendSocket({ type: 'call_accept', friendship_id: invite.friendship_id, mode: invite.mode });
      return;
    }
    if (act === 'decline-call' && pendingInvite) {
      ctx.sendSocket({ type: 'call_decline', friendship_id: pendingInvite.friendship_id, mode: pendingInvite.mode });
      pendingInvite = null;
      $('#call-invite', root)?.remove();
      return;
    }
    if (act === 'hangup') return endCall();
    if (act === 'send') {
      const input = $('#ci', root), text = input.value.trim();
      if (!text) return;
      input.value = '';
      const m = await api(`/chats/${open.friendship_id}/messages`, { method: 'POST', body: { text } });
      if (!msgs.some(x => x.id === m.id)) { msgs.push(m); paint(); }
    }
  });

  api('/friends').then(f => { friends = f; list(); }).catch(e => toast(e.message));
  return () => { endCall(); offs.forEach(off => off()); };
}
