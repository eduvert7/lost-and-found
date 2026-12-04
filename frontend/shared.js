/* shared.js - API address, login state and fetch helper used by every page. */
const PRODUCTION_API = "https://lost-and-found-ba2s.onrender.com";   // <- paste your Render URL here (no trailing slash)
const API_BASE = ["localhost", "127.0.0.1"].includes(location.hostname)
    ? "http://127.0.0.1:5000"        // running locally with Live Server
    : PRODUCTION_API;                // running on Netlify

const Auth = {
    get token() { try { return localStorage.getItem("lf_token"); } catch (e) { return null; } },
    get name()  { try { return localStorage.getItem("lf_name"); } catch (e) { return null; } },
    save(token, name) { try { localStorage.setItem("lf_token", token); localStorage.setItem("lf_name", name || ""); } catch (e) {} },
    clear() { try { localStorage.removeItem("lf_token"); localStorage.removeItem("lf_name"); } catch (e) {} },
};

const esc = s => String(s ?? "").replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(path, opts = {}) {
    const headers = { ...(opts.headers || {}) };
    if (!(opts.body instanceof FormData)) headers["Content-Type"] = "application/json";
    if (Auth.token) headers["Authorization"] = "Bearer " + Auth.token;
    let r;
    try { r = await fetch(API_BASE + path, { ...opts, headers }); }
    catch (e) { const err = new Error("Cannot reach the server"); err.status = 0; throw err; }
    const data = await r.json().catch(() => ({}));
    if (!r.ok) { const err = new Error(data.error || `Request failed (HTTP ${r.status}) - see the backend terminal`); err.status = r.status; throw err; }
    return data;
}

/* Safe CSS background value for a user-supplied image URL (blocks quote/paren injection). */
const cssUrl = u => "url('" + String(u).replace(/[\s'"()\\]/g, c => "%" + c.charCodeAt(0).toString(16).padStart(2, "0")) + "')";
const isImg = u => typeof u === "string" && /^https?:\/\//.test(u);