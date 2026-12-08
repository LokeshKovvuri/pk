import { api } from '../api.js';
import { $, actions, confirmTap, toast } from '../ui.js';

export function mount(root) {
  let reports = [];

  function draw() {
    root.innerHTML = `<div class="group" style="margin-top:0">Open reports</div>${reports.length
      ? reports.map(r => `<div class="p"><div class="t">${r.kind} #${r.target_id}</div><div class="meta">Reported by user #${r.reporter_id} \u00b7 ${new Date(r.created_at).toLocaleString()}</div>
        <div class="act"><button data-act="dismiss" data-id="${r.id}">Dismiss</button><button class="del" data-act="remove" data-id="${r.id}">Remove / suspend</button></div></div>`).join('')
      : '<div class="empty">No open reports.</div>'}`;
  }

  async function load() { reports = await api('/admin/reports'); draw(); }

  actions(root, async (act, button) => {
    if (!confirmTap(button, 'Tap again to confirm')) return;
    await api(`/admin/reports/${button.dataset.id}/resolve`, { method: 'POST', body: { action: act } });
    toast(act === 'remove' ? 'Moderation action applied' : 'Report dismissed');
    await load();
  });

  load().catch(error => toast(error.message));
}
