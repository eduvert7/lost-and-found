/* api-connector.js - plugs the existing frontend into the Flask API WITHOUT editing
   script.js / index.html / style.css. Add these two lines to index.html, after script.js:
       <script src="shared.js"></script>
       <script src="api-connector.js"></script>
   (shared.js must be loaded first - it holds API_BASE.) If the API is unreachable the
   static demo cards stay as they are. */
const imgClass = n => {
    n = n.toLowerCase();
    return n.includes("wallet") ? "wallet" : n.includes("calculator") ? "calculator"
         : n.includes("bottle") ? "bottle" : /earbud|earphone|airpod|headphone/.test(n) ? "earbuds" : "";
};

function renderItems(items) {
    document.getElementById("itemsGrid").innerHTML = items.map((it, i) => `
      <article class="item-card" data-type="${esc(it.type)}" data-name="${esc(it.name.toLowerCase())}">
        <div class="item-image ${imgClass(it.name)}"
             ${isImg(it.image_url) ? `style="background-image:${esc(cssUrl(it.image_url))};background-size:cover;background-position:center"` : ""}>
          <span>${String(i + 1).padStart(2, "0")}</span></div>
        <div class="item-content">
          <div class="item-top"><span class="status ${esc(it.type)}">${esc(it.type.toUpperCase())}</span>
            <span class="date">${esc(it.date_label)}</span></div>
          <h3>${esc(it.name)}</h3><p>${esc(it.description)}</p>
          <div class="item-location"><span>↳</span> ${esc(it.location)}</div>
        </div></article>`).join("");
}

async function refreshBoard() {
    try {
        const [items, stats] = await Promise.all([api("/api/items"), api("/api/stats")]);
        renderItems(items.items);
        document.getElementById("lostCount").innerText = stats.lost;
        document.getElementById("foundCount").innerText = stats.found;
        document.querySelector(".stats div:nth-child(3) strong").innerText = stats.reunited;
    } catch (e) { console.warn("API offline - showing static demo data.", e.message); }
}

/* Adds a "Photo" field to the report modal (index.html itself is not edited). */
function addPhotoField() {
    const form = document.querySelector("#modal form");
    if (!form || document.getElementById("itemImage")) return;
    const label = document.createElement("label");
    label.innerHTML = `Photo (optional, max 5 MB)
        <input id="itemImage" type="file" accept="image/png,image/jpeg,image/webp">
        <small id="photoHint" style="color:var(--muted)"></small>`;
    form.insertBefore(label, form.querySelector("button"));
    const input = label.querySelector("input");
    if (!Auth.token) {
        input.disabled = true;
        label.querySelector("#photoHint").textContent = "Log in to attach a photo.";
    }
}

/* Replaces the demo-only submitReport from script.js (same name, same form). */
async function submitReport(event) {
    event.preventDefault();
    const payload = {
        type: reportType,
        name: document.getElementById("itemName").value,
        location: document.getElementById("itemLocation").value,
        description: document.getElementById("itemDescription").value,
    };
    try {
        const photo = document.getElementById("itemImage")?.files[0];
        if (photo) {
            if (photo.size > 5 * 1024 * 1024) throw new Error("Photo is larger than 5 MB");
            const fd = new FormData(); fd.append("file", photo); fd.append("kind", "image");
            payload.image_url = (await api("/api/upload", { method: "POST", body: fd })).url;
        }
        const res = await api("/api/items", { method: "POST", body: JSON.stringify(payload) });
        let msg = res.message;
        if (res.matches.length) msg += `\n\nPossible match: "${res.matches[0].item.name}" (${res.matches[0].score}% match). Verify ownership before claiming.`;
        alert(msg);
        document.querySelector("#modal form").reset();
        closeModal();
        refreshBoard();
    } catch (e) { alert("Could not submit report: " + e.message); }
}

/* Replaces the fake runMatch: shows the best real match from the database. */
async function runMatch() {
    const el = document.getElementById("matchScore");
    try {
        const { matches } = await api("/api/matches/top?limit=1");
        if (!matches.length) { el.innerText = "No matches yet"; return; }
        const m = matches[0], items = document.querySelectorAll("#matchCard .match-item");
        [[items[0], m.lost], [items[1], m.found]].forEach(([box, it]) => {
            box.querySelector("h3").innerText = it.name;
            box.querySelector("p").innerText = `${it.location} · ${it.date_label}`;
        });
        document.querySelector("#matchCard .match-reasons").innerHTML =
            m.reasons.slice(0, 4).map(r => `<span>✓ ${esc(r)}</span>`).join("");
        let s = 0; el.innerText = "0%";
        const t = setInterval(() => { s = Math.min(s + 5, m.score); el.innerText = s + "%";
            if (s >= m.score) clearInterval(t); }, 40);
    } catch (e) { el.innerText = "Offline"; }
}

/* Nav: Login / Dashboard link (index.html itself is not edited). */
document.addEventListener("DOMContentLoaded", () => {
    const nav = document.querySelector(".nav-links");
    if (nav) {
        const a = document.createElement("a");
        a.href = Auth.token ? "dashboard.html" : "account.html";
        a.textContent = Auth.token ? "Dashboard" : "Log in";
        nav.insertBefore(a, nav.querySelector(".report-btn"));
    }
    addPhotoField();
    refreshBoard();
});