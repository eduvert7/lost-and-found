const $ = id => document.getElementById(id);
const LABEL = { lost: "Lost", potential_match: "Potential match", claim_pending: "Claim pending", reunited: "Reunited",
    unclaimed: "Unclaimed", pending: "Pending", info_requested: "Info requested", accepted: "Accepted", rejected: "Rejected" };
const badge = s => `<span class="badge ${esc(s)}">${esc(LABEL[s] || s)}</span>`;
let D = null, ctx = null;

async function load() {
    if (!Auth.token) { location.href = "account.html"; return; }
    try { D = await api("/api/dashboard"); }
    catch (e) {
        if (e.status === 401) { Auth.clear(); location.href = "account.html"; }
        else $("error").textContent = e.message;
        return;
    }
    render();
}

function render() {
    const c = D.claims;
    $("summary").innerHTML = [
        [D.lost_items.active, "lost items active"], [D.lost_items.potential_matches, "potential matches"],
        [D.found_items.reported, "found reports"], [D.found_items.reunited, "reunited"],
        [c.pending, "claims pending"], [c.accepted, "claims accepted"],
    ].map(([n, l]) => `<div><strong>${n}</strong><span>${l}</span></div>`).join("");

    $("matches").innerHTML = D.potential_matches.map(m => `
      <div class="panel"><div>
        <h3>${esc(m.lost.name)} → ${esc(m.found.name)}</h3>
        <p>${esc(m.found.location)} · found ${esc(m.found.date_label)} — ${esc(m.found.description)}</p>
        <div class="reasons">${m.reasons.map(r => `<span>✓ ${esc(r)}</span>`).join("")}</div>
      </div><div class="actions"><span class="score">${m.score}%</span>
        ${m.lost.status === "claim_pending" ? badge("claim_pending")
          : `<button class="small-btn solid" data-act="claim" data-match="${esc(m.match_id)}" data-name="${esc(m.found.name)}">This is mine — claim</button>`}
      </div></div>`).join("") || `<p class="empty">No potential matches yet. We re-check every time a new report comes in.</p>`;

    $("review").innerHTML = c.to_review.map(r => `
      <div class="panel"><div>
        <h3>${esc(r.found_name)} <span style="font-size:13px;color:var(--muted)">claimed as “${esc(r.lost_name)}” · ${r.score}% match</span></h3>
        <div class="note-box"><b>Claimant says:</b> ${esc(r.identifying_details || "— (proof only)")}</div>
        ${r.status === "info_requested" ? `<p>You asked: “${esc(r.finder_message)}” — waiting for the owner.</p>` : ""}
      </div><div class="actions">${badge(r.status)}
        ${r.proof_url ? `<button class="small-btn" data-act="proof" data-id="${esc(r.id)}">View proof</button>` : ""}
        <button class="small-btn solid" data-act="accept" data-id="${esc(r.id)}">Accept</button>
        <button class="small-btn" data-act="info" data-id="${esc(r.id)}">Ask for more info</button>
        <button class="small-btn" data-act="reject" data-id="${esc(r.id)}">Reject</button>
      </div></div>`).join("") || `<p class="empty">Nothing to review.</p>`;

    $("claims").innerHTML = c.submitted.map(x => `
      <div class="panel"><div>
        <h3>${esc(x.found_name)}</h3>
        <p>for your “${esc(x.lost_name)}” · ${esc(x.location)}</p>
        ${x.finder_message ? `<div class="note-box"><b>Finder:</b> ${esc(x.finder_message)}</div>` : ""}
      </div><div class="actions">${badge(x.status)}
        ${x.status === "info_requested" ? `<button class="small-btn solid" data-act="reply" data-id="${esc(x.id)}" data-name="${esc(x.found_name)}">Reply</button>` : ""}
      </div></div>`).join("") || `<p class="empty">You haven't made any claims.</p>`;

    const all = [...D.lost_items.items, ...D.found_items.items];
    $("reports").innerHTML = all.map(i => `
      <div class="panel"><div><h3>${esc(i.name)}</h3>
        <p>${esc(i.type.toUpperCase())} · ${esc(i.location)} · ${esc(i.date_label)}</p></div>
        <div class="actions">${badge(i.status)}</div></div>`).join("")
        || `<p class="empty">No reports yet — use “+ Report item” on the home page while logged in.</p>`;
}

/* ---------- modal (claim + reply share one form) ---------- */
function openModal(c) {
    ctx = c;
    $("mEyebrow").textContent = c.kind === "claim" ? "OWNERSHIP CLAIM" : "MORE INFORMATION";
    $("mTitle").textContent = c.kind === "claim" ? "Prove it’s yours" : "Reply to the finder";
    $("mSub").textContent = c.name;
    $("cSubmit").textContent = c.kind === "claim" ? "Submit claim →" : "Send reply →";
    $("claimForm").reset(); $("cMsg").textContent = "";
    $("modal").classList.add("show");
}
const closeModal = () => $("modal").classList.remove("show");
$("closeModal").onclick = closeModal;
$("modal").onclick = e => { if (e.target === $("modal")) closeModal(); };

$("claimForm").onsubmit = async e => {
    e.preventDefault();
    const msg = $("cMsg"); msg.className = "msg"; msg.textContent = "Sending…";
    try {
        const body = { identifying_details: $("cDetails").value.trim() };
        const file = $("cFile").files[0];
        if (file) {
            const fd = new FormData(); fd.append("file", file); fd.append("kind", "proof");
            body.proof_url = (await api("/api/upload", { method: "POST", body: fd })).url;
        }
        if (ctx.kind === "claim") await api("/api/claims", { method: "POST", body: JSON.stringify({ ...body, match_id: ctx.id }) });
        else await api("/api/claims/" + ctx.id, { method: "PATCH", body: JSON.stringify(body) });
        closeModal(); load();
    } catch (err) { msg.className = "msg error"; msg.textContent = err.message; }
};

/* ---------- finder actions ---------- */
async function decide(id, action, message) {
    try { await api("/api/claims/" + id, { method: "PATCH", body: JSON.stringify({ action, message }) }); load(); }
    catch (err) { alert(err.message); }
}

document.addEventListener("click", async e => {
    const b = e.target.closest("[data-act]"); if (!b) return;
    const { act, id, match, name } = b.dataset;
    if (act === "claim") openModal({ kind: "claim", id: match, name });
    else if (act === "reply") openModal({ kind: "reply", id, name });
    else if (act === "accept") { if (confirm("Accept this claim and mark both items as reunited?")) decide(id, "accept"); }
    else if (act === "reject") { const m = prompt("Optional message to the claimant:"); if (m !== null) decide(id, "reject", m); }
    else if (act === "info") { const m = prompt("What do you need to know? (e.g. 'Which pocket is the tear in?')"); if (m) decide(id, "request_info", m); }
    else if (act === "proof") {
        try { window.open((await api(`/api/claims/${id}/proof`)).url, "_blank", "noopener"); } catch (err) { alert(err.message); }
    }
});

$("logout").onclick = () => { Auth.clear(); location.href = "account.html"; };
load();