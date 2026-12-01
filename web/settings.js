/* Service-owned persistent settings; credentials never enter browser storage. */
(function () {
 function controller(prefix, endpoint, central) {
  const $ = (id) => document.getElementById(`${prefix}-${id}`);
  let fields = [];
  let loaded = false;
  let busy = false;
  let epoch = 0;

  function reset() {
    epoch += 1; loaded = false; busy = false; fields = [];
    if (central) {
      document.getElementById("central-settings-section").open = false;
    }
    if (central || !window.RMM_WORKSPACE_MODE) document.getElementById("beacon-section").classList.add("hidden");
    $("fields").replaceChildren(); $("fields").disabled = true;
    $("save").disabled = true; $("add-credential").disabled = true;
    $("credential-key").value = ""; $("credential-value").value = "";
    $("credential-key").disabled = true; $("credential-value").disabled = true;
    $("reload").disabled = false; status("");
  }

  function status(message, error = false) {
    $("status").textContent = message;
    $("status").classList.toggle("error", error);
  }

  function valueText(value, type) {
    return type === "json" ? JSON.stringify(value, null, 2) : String(value ?? "");
  }

  function render(snapshot) {
    if (!snapshot || !Array.isArray(snapshot.settings)) throw new Error("Invalid settings response.");
    fields = [];
    $("fields").replaceChildren();
    const groups = new Map();
    for (const setting of snapshot.settings) {
      const isShared = central && setting.scopes?.includes("workspace");
      if (isShared) continue;
      let group = groups.get(setting.group);
      if (!group) {
        group = document.createElement("fieldset");
        const legend = document.createElement("legend"); legend.textContent = setting.group || "General";
        group.append(legend); groups.set(setting.group, group); $("fields").append(group);
        if (setting.group === "Cloudflare") {
          const guidance = document.createElement("p"); guidance.className = "ai-hint";
          guidance.textContent = "Create a remotely managed tunnel and published hostname route in Cloudflare. Point the route to the beacon listener reachable from cloudflared (normally http://127.0.0.1:8081), then select named and enter the HTTPS public URL and tunnel connector token. Save, then start the profile under Beacon transport below to apply these settings. Starting replaces any running profile. Connector readiness does not verify DNS or the published route.";
          group.append(guidance);
        }
      }
      const row = document.createElement("div"); row.className = "service-setting";
      const label = document.createElement("label"); label.textContent = setting.label || setting.key;
      const input = document.createElement(setting.secret ? "input" : setting.choices?.length ? "select" : setting.type === "json" ? "textarea" : "input");
      input.id = `${central ? "central-setting" : "service-setting"}-${setting.key}`; label.htmlFor = input.id;
      input.autocomplete = "off";
      const initial = setting.saved_value !== null && setting.saved_value !== undefined ? setting.saved_value : setting.value;
      if (setting.secret) {
        input.type = "password"; input.value = "";
        input.placeholder = setting.saved && setting.restart_required ? "Saved — restart pending" :
          setting.configured ? "Configured — leave blank to keep" : "Not configured";
        input.autocomplete = "new-password";
      } else if (setting.choices?.length) {
        for (const choice of setting.choices) {
          const option = document.createElement("option"); option.value = choice; option.textContent = choice; input.append(option);
        }
        input.value = initial;
      } else if (setting.type === "boolean") {
        input.type = "checkbox"; input.checked = Boolean(initial);
      } else {
        input.type = setting.type === "integer" || setting.type === "number" ? "number" : "text";
        if (input.type === "number") input.step = setting.type === "integer" ? "1" : "any";
        if (setting.minimum !== null && setting.minimum !== undefined) input.min = setting.minimum;
        if (setting.maximum !== null && setting.maximum !== undefined) input.max = setting.maximum;
        input.value = valueText(initial, setting.type);
        if (setting.type === "json") { input.rows = 4; input.spellcheck = false; }
      }
      const help = document.createElement("p"); help.id = `${input.id}-help`; help.className = "ai-hint";
      help.textContent = `${setting.key} · Source: ${setting.source}${setting.restart_required ? " · Restart pending" : ""}${setting.saved ? " · Saved override present" : ""}. ` +
        (setting.secret ? `Leave blank to keep the current secret. Values are never returned.${setting.type === "json" ? " Enter a JSON object or array to replace it." : ""}` : `Effective value: ${valueText(setting.value, setting.type)}.`);
      input.setAttribute("aria-describedby", help.id);
      const resetLabel = document.createElement("label"); resetLabel.className = "service-setting-reset";
      const reset = document.createElement("input"); reset.type = "checkbox";
      const resetText = document.createElement("span"); resetText.textContent = " Remove saved override (environment or default will apply)";
      resetLabel.append(reset, resetText);
      reset.addEventListener("change", () => { input.disabled = reset.checked; });
      row.append(label, input, help, resetLabel); group.append(row);
      fields.push({ setting, input, reset, initial });
    }
    $("scope").textContent = snapshot.scope === "workspace" ? "These settings apply to this workspace. Changes can require a workspace restart. Environment variables override saved values." : "These settings apply to the central server. Cloudflare settings apply on the next profile start; other settings can require a central service restart. Environment variables override saved values.";
    loaded = true;
    if (snapshot.scope === "server") document.getElementById("beacon-section").classList.remove("hidden");
    status(snapshot.restart_required ? "Saved changes are pending a process restart." : "Settings loaded.");
  }

  async function request(method, values) {
    const response = await window.rmmApi(endpoint, { method, headers: { "Content-Type": "application/json" },
      ...(values === undefined ? {} : { body: JSON.stringify({ settings: values }) }) });
    if (response.status !== 200) throw new Error(response.data?.detail || response.data?.error || `HTTP ${response.status}`);
    return response.data;
  }

  function changes() {
    const result = {};
    for (const { setting, input, reset, initial } of fields) {
      if (reset.checked) { result[setting.key] = null; continue; }
      if (setting.secret) {
        if (input.value !== "") {
          if (setting.type === "json") {
            try { result[setting.key] = JSON.parse(input.value); } catch { throw new Error(`${setting.label}: invalid JSON.`); }
          } else result[setting.key] = input.value;
        }
        continue;
      }
      let value = input.value;
      if (setting.type === "boolean") value = input.checked;
      else if (setting.type === "integer" || setting.type === "number") {
        if (!input.value.trim()) throw new Error(`${setting.label}: enter a number or remove the saved override.`);
        value = Number(input.value);
        if (!Number.isFinite(value) || (setting.type === "integer" && !Number.isSafeInteger(value))) throw new Error(`${setting.label}: invalid ${setting.type}.`);
      } else if (setting.type === "json") {
        try { value = JSON.parse(input.value); } catch { throw new Error(`${setting.label}: invalid JSON.`); }
      }
      if (JSON.stringify(value) !== JSON.stringify(initial)) result[setting.key] = value;
    }
    return result;
  }

  function cloudflareChangesPending() {
    if (busy || !loaded) return true;
    return fields.some(({ setting, input, reset, initial }) =>
      setting.group === "Cloudflare" && (reset.checked ||
        (setting.secret ? input.value !== "" : input.value !== String(initial ?? ""))));
  }

  async function perform(action) {
    if (busy) return;
    const operationEpoch = epoch;
    const current = () => operationEpoch === epoch;
    busy = true; $("fields").disabled = true; $("save").disabled = true; $("reload").disabled = true; $("add-credential").disabled = true;
    $("credential-key").disabled = true; $("credential-value").disabled = true;
    try { await action(current); } catch (error) { if (current()) status(error.message, true); }
    finally {
      if (!current()) return;
      busy = false; $("fields").disabled = !loaded; $("save").disabled = !loaded; $("reload").disabled = false; $("add-credential").disabled = !loaded;
      $("credential-key").disabled = !loaded; $("credential-value").disabled = !loaded;
    }
  }

  async function load() {
    if (busy) return;
    loaded = false;
    await perform(async (current) => { status("Loading service settings…"); const snapshot = await request("GET"); if (current()) render(snapshot); });
  }

  document.addEventListener("DOMContentLoaded", () => {
    if (!central) document.getElementById("service-settings-title").textContent = window.RMM_WORKSPACE_MODE ? "Workspace configuration" : "Central configuration";
    $("reload").addEventListener("click", load);
    $("save").addEventListener("click", () => perform(async (current) => {
      const values = changes();
      if (!Object.keys(values).length) { status("No changes to save."); return; }
      status("Saving settings…"); const snapshot = await request("PATCH", values); if (!current()) return; render(snapshot);
      const tunnelHint = snapshot.scope === "server" ? " Cloudflare settings apply on the next profile start." : "";
      status(snapshot.restart_required ? `Settings saved. Some changes require restarting ${central ? "the central service" : "this process"}.${tunnelHint}` : `Settings saved.${tunnelHint} Environment overrides still take precedence.`);
    }));
    $("add-credential").addEventListener("click", () => perform(async (current) => {
      if (Object.keys(changes()).length) throw new Error("Save or reload your other settings before adding a credential.");
      const key = $("credential-key").value.trim();
      const value = $("credential-value").value;
      if (!/^RMM_PLUGIN_TOKEN_[A-Z0-9_]{1,100}$/.test(key)) throw new Error("Use RMM_PLUGIN_TOKEN_<NAME> with uppercase letters, digits, or underscores.");
      if (!value) throw new Error("Enter a credential value.");
      status("Saving credential…"); const snapshot = await request("PATCH", { [key]: value }); if (!current()) return; render(snapshot);
      $("credential-key").value = ""; $("credential-value").value = "";
      status(`Credential saved. Restart ${central ? "the central service" : "this process"}, then select its key in the plugin source editor.`);
    }));
    if (central) document.getElementById("central-settings-section").addEventListener("toggle", () => {
      if (document.getElementById("central-settings-section").open && !loaded) return load();
    });
    else document.getElementById("config-toggle-btn").addEventListener("click", load);
    if (central) document.getElementById("ui-config-dialog").addEventListener("close", reset);
  });
 if (central || !window.RMM_WORKSPACE_MODE) {
   window.resetRmmCentralSettings = reset;
   window.rmmCloudflareSettingsDirty = cloudflareChangesPending;
 }
 }
 controller("service-settings", "/settings", false);
 document.addEventListener("DOMContentLoaded", () => {
   const owner = window.RMM_WORKSPACE_MODE ? "central-settings-section" : "service-settings-section";
   document.getElementById(owner).append(document.getElementById("beacon-section"));
 });
 if (window.RMM_WORKSPACE_MODE) {
   document.addEventListener("DOMContentLoaded", () => document.getElementById("central-settings-section").classList.remove("hidden"));
   controller("central-settings", "/central/settings", true);
 }
})();
