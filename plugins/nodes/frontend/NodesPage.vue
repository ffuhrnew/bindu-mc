<template>
    <div class="flex flex-col flex-1 overflow-hidden min-w-0 sm:min-w-[500px] dark:bg-zinc-950">
        <div class="overflow-y-auto p-3 space-y-3 text-gray-900 dark:text-zinc-100">

            <!-- list -->
            <template v-if="!selected">
                <h1 class="text-lg font-semibold">{{ $t("nodes.title") }}</h1>

                <div class="rounded border border-gray-200 dark:border-zinc-700 p-3 text-sm space-y-1">
                    <div class="font-semibold">{{ $t("nodes.your_identity") }}</div>
                    <div class="break-all font-mono text-xs">{{ identity || "…" }}</div>
                    <div class="text-gray-600 dark:text-zinc-400">{{ $t("nodes.identity_help") }}</div>
                </div>

                <form class="rounded border border-gray-200 dark:border-zinc-700 p-3 space-y-2" @submit.prevent="addNode">
                    <div class="font-semibold text-sm">{{ $t("nodes.add_title") }}</div>
                    <input v-model="newHash" type="text" inputmode="latin" autocapitalize="off" autocomplete="off" spellcheck="false"
                           :placeholder="$t('nodes.hash_placeholder')" class="w-full rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-2 text-sm font-mono"/>
                    <input v-model="newName" type="text" :placeholder="$t('nodes.name_optional')" maxlength="60"
                           class="w-full rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-2 text-sm"/>
                    <button type="submit" :disabled="!hashOk(newHash)"
                            class="rounded bg-gray-600 dark:bg-zinc-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40">{{ $t("nodes.add") }}</button>
                    <div v-if="addError" class="text-sm text-red-600 dark:text-red-400">{{ addError }}</div>
                </form>

                <div v-if="loadError" class="rounded bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-200 p-2 text-sm">{{ loadError }}</div>
                <div v-if="nodes.length === 0 && !loadError" class="text-sm text-gray-600 dark:text-zinc-400">{{ $t("nodes.none_yet") }}</div>

                <ul class="divide-y divide-gray-200 dark:divide-zinc-800 rounded border border-gray-200 dark:border-zinc-700">
                    <li v-for="n in nodes" :key="n.hash">
                        <button type="button" class="w-full text-left p-3 hover:bg-gray-50 dark:hover:bg-zinc-900" @click="select(n)">
                            <div class="font-semibold">{{ n.name || n.hash.slice(0, 8) }}</div>
                            <div class="text-xs text-gray-600 dark:text-zinc-400 font-mono truncate">{{ n.hash }}</div>
                            <div v-if="n.last" class="text-xs text-gray-500 dark:text-zinc-500">{{ $t("nodes.last_reached") }} {{ ago(n.last) }}</div>
                        </button>
                    </li>
                </ul>
            </template>

            <!-- detail -->
            <template v-else>
                <button type="button" class="text-sm text-blue-600 dark:text-blue-400" @click="back">← {{ $t("nodes.all_nodes") }}</button>
                <div>
                    <h1 class="text-lg font-semibold">{{ selected.name || selected.hash.slice(0, 8) }}</h1>
                    <div class="break-all font-mono text-xs text-gray-600 dark:text-zinc-400">{{ selected.hash }}</div>
                </div>

                <div class="flex flex-wrap gap-2">
                    <button type="button" :disabled="busy" class="rounded bg-gray-600 dark:bg-zinc-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40" @click="doPing">{{ $t("nodes.test") }}</button>
                    <button type="button" :disabled="busy" class="rounded bg-gray-600 dark:bg-zinc-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40" @click="doStatus">{{ $t("nodes.load_status") }}</button>
                    <button type="button" :disabled="busy" class="rounded border border-gray-400 dark:border-zinc-600 px-3 py-2 text-sm" @click="forget">{{ $t("nodes.remove") }}</button>
                </div>

                <div v-if="busy" class="text-sm text-gray-600 dark:text-zinc-400">{{ $t("nodes.busy") }}</div>
                <div v-if="error" class="rounded bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-200 p-2 text-sm break-words">{{ error }}</div>

                <div v-if="result" class="rounded border border-gray-200 dark:border-zinc-700 divide-y divide-gray-200 dark:divide-zinc-800 text-sm">
                    <div v-for="row in rows" :key="row[0]" class="flex justify-between gap-3 p-2">
                        <span class="text-gray-600 dark:text-zinc-400">{{ row[0] }}</span>
                        <span class="text-right break-all">{{ row[1] }}</span>
                    </div>
                </div>

                <div v-if="notice" class="rounded bg-yellow-100 dark:bg-yellow-950 text-yellow-900 dark:text-yellow-100 p-2 text-sm">{{ notice }}</div>

                <!-- no schema yet -->
                <div v-if="status && status.schema_missing" class="rounded border border-gray-200 dark:border-zinc-700 p-3 space-y-2 text-sm">
                    <div class="font-semibold">{{ $t("set.no_schema_title") }}</div>
                    <div class="text-gray-600 dark:text-zinc-400">{{ $t("set.no_schema_help") }}</div>
                    <div v-for="d in (status.donors || [])" :key="d.dest">
                        <button type="button" :disabled="busy" class="rounded border border-gray-400 dark:border-zinc-600 px-3 py-2 text-sm" @click="adopt(d)">
                            {{ $t("set.adopt", { name: d.name, n: d.namespaces }) }}
                        </button>
                    </div>
                    <button type="button" :disabled="busy" class="rounded border border-gray-400 dark:border-zinc-600 px-3 py-2 text-sm" @click="fetchSchema">{{ $t("set.fetch") }}</button>
                    <div class="text-xs text-gray-600 dark:text-zinc-400">{{ $t("set.fetch_warning") }}</div>
                </div>

                <!-- settings -->
                <template v-if="status && status.schema">
                    <div class="flex items-center gap-2">
                        <h2 class="font-semibold">{{ $t("set.title") }}</h2>
                        <span v-if="status.cache && status.cache.status === 'stale'" class="rounded bg-yellow-100 dark:bg-yellow-950 text-yellow-900 dark:text-yellow-100 px-2 text-xs">{{ $t("set.schema_stale") }}</span>
                        <span v-if="status.cache && status.cache.status === 'adopted'" class="rounded bg-yellow-100 dark:bg-yellow-950 text-yellow-900 dark:text-yellow-100 px-2 text-xs">{{ $t("set.schema_adopted") }}</span>
                    </div>
                    <div class="text-xs text-gray-600 dark:text-zinc-400">{{ $t("set.how_it_works") }}</div>

                    <div v-if="pendingList.length" class="rounded border border-yellow-400 dark:border-yellow-700 p-3 space-y-2 text-sm">
                        <div class="font-semibold">{{ $t("set.pending_title", { n: pendingList.length }) }}</div>
                        <ul class="font-mono text-xs break-all space-y-1">
                            <li v-for="p in pendingList" :key="p.key">
                                {{ p.label }}: {{ p.from }} → {{ p.to }}
                                <span v-if="p.risk" class="text-red-600 dark:text-red-400">⚠ {{ $t("risk." + p.risk) }}</span>
                                <span v-if="p.reboot" class="text-gray-500"> ({{ $t("set.reboot_required") }})</span>
                            </li>
                        </ul>
                        <div class="flex flex-wrap gap-2">
                            <button type="button" :disabled="busy" class="rounded bg-red-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40" @click="commit">{{ $t("set.commit") }}</button>
                            <button type="button" :disabled="busy" class="rounded border border-gray-400 dark:border-zinc-600 px-3 py-2 text-sm" @click="discard">{{ $t("set.discard") }}</button>
                        </div>
                    </div>

                    <details v-for="ns in nsList" :key="ns.id" class="rounded border border-gray-200 dark:border-zinc-700" :style="{ marginLeft: ns.depth * 12 + 'px' }">
                        <summary class="cursor-pointer p-2 text-sm font-semibold">{{ ns.name }} <span class="text-xs font-normal text-gray-500">({{ ns.fields.length }})</span></summary>
                        <div class="divide-y divide-gray-200 dark:divide-zinc-800">
                            <div v-for="f in ns.fields" :key="f.id" class="p-2 space-y-1">
                                <div class="flex flex-wrap items-center gap-2 text-sm">
                                    <span class="font-medium">{{ f.name }}</span>
                                    <span v-if="riskOf(ns, f)" class="rounded bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-200 px-2 text-xs">⚠ {{ $t("risk." + riskOf(ns, f)) }}</span>
                                    <span v-if="f.flags.includes('reboot_required')" class="rounded bg-gray-200 dark:bg-zinc-800 px-2 text-xs">{{ $t("set.reboot_required") }}</span>
                                    <span v-if="hasDraft(ns, f)" class="rounded bg-yellow-100 dark:bg-yellow-950 text-yellow-900 dark:text-yellow-100 px-2 text-xs">{{ $t("set.draft") }}</span>
                                </div>

                                <div v-if="hidden(f)" class="text-xs italic text-gray-500">{{ $t("set.hidden") }}</div>
                                <div v-else-if="f.type === 'void' || f.type === 'none'" class="text-xs italic text-gray-500">–</div>
                                <div v-else-if="f.flags.includes('read_only')" class="font-mono text-xs break-all">{{ shown(ns, f) }} <span class="text-gray-500">({{ $t("set.read_only") }})</span></div>
                                <template v-else>
                                    <input v-if="f.type === 'bool'" type="checkbox" :checked="!!cur(ns, f)" @change="setEdit(ns, f, $event.target.checked)"/>
                                    <select v-else-if="f.type === 'enum'" :value="cur(ns, f)" class="rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-1 text-sm" @change="setEdit(ns, f, Number($event.target.value))">
                                        <option v-for="(v, idx) in (f.enum_values || [])" :key="v" :value="v">{{ (f.enum_labels && f.enum_labels[idx]) || v }}</option>
                                    </select>
                                    <input v-else-if="f.type === 'int' || f.type === 'float'" type="number" :value="cur(ns, f)"
                                           :min="f.type === 'int' ? f.min_i : f.min_f" :max="f.type === 'int' ? f.max_i : f.max_f" :step="f.type === 'int' ? 1 : 'any'"
                                           class="w-48 rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-1 text-sm" @input="setEdit(ns, f, $event.target.value)"/>
                                    <textarea v-else-if="f.type === 'byteslist'" :value="listText(cur(ns, f))" rows="3" spellcheck="false" autocomplete="off" autocapitalize="off"
                                              class="w-full rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-1 text-xs font-mono" @input="setEdit(ns, f, $event.target.value)"></textarea>
                                    <input v-else type="text" :value="cur(ns, f)" :maxlength="f.type === 'string' ? f.max_len : undefined" spellcheck="false" autocomplete="off" autocapitalize="off"
                                           class="w-full rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-1 text-sm" :class="{ 'font-mono': f.type === 'bytes' }" @input="setEdit(ns, f, $event.target.value)"/>
                                    <div class="text-xs text-gray-500">{{ hint(f) }}</div>
                                </template>
                                <div v-if="fieldErrors[key(ns, f)]" class="text-xs text-red-600 dark:text-red-400">{{ fieldErrors[key(ns, f)] }}</div>
                            </div>
                        </div>
                    </details>

                    <div class="flex flex-wrap gap-2">
                        <button type="button" :disabled="busy || editCount === 0" class="rounded bg-gray-600 dark:bg-zinc-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40" @click="saveDraft">{{ $t("set.save_draft", { n: editCount }) }}</button>
                        <button type="button" :disabled="busy || editCount === 0" class="rounded border border-gray-400 dark:border-zinc-600 px-3 py-2 text-sm disabled:opacity-40" @click="edits = {}; fieldErrors = {}">{{ $t("set.reset_edits") }}</button>
                    </div>
                </template>

                <details class="rounded border border-gray-200 dark:border-zinc-700 p-2 text-xs" @toggle="onLogToggle">
                    <summary class="cursor-pointer text-sm">{{ $t("nodes.log") }}</summary>
                    <div v-if="log.length === 0" class="pt-2 text-gray-500">{{ $t("nodes.log_empty") }}</div>
                    <div v-for="e in log" :key="e.id" class="pt-1 font-mono break-all" :class="{ 'text-red-600 dark:text-red-400': e.error }">
                        {{ time(e.t) }} {{ e.text }}
                    </div>
                </details>
            </template>
        </div>
    </div>
</template>

<script>
const HASH = /^[0-9a-f]{32}$/;
// Heuristics for fields that can lock you out. They only warn, they never block.
const RISK_ACCESS = /allow|access|authori[sz]|whitelist|management|mgmt|remote|identit|acl|permission/i;
const RISK_RADIO = /frequen|bandwidth|spreading|coding|lora|channel|modulation/i;
const RISK_INTERFACE = /interface/i;
const SECRET = /private|secret|passw|passphrase|psk|identity.?key|(^|[ _])key$/i;

export default {
    name: "NodesPage",
    data() {
        return {
            nodes: [], identity: "", loadError: "",
            newHash: "", newName: "", addError: "",
            selected: null, busy: false, error: "", notice: "", result: null,
            status: null, edits: {}, fieldErrors: {},
            log: [], logLast: 0, logTimer: null, logPolling: false,
        };
    },
    computed: {
        rows() {
            const r = this.result;
            if (!r) return [];
            const info = r.info || {};
            const rows = [[this.$t("nodes.firmware"), info.firmware ?? "?"], [this.$t("nodes.schema_version"), info.schema_version ?? "?"],
                          [this.$t("nodes.needs_reboot"), info.needs_reboot ? this.$t("common.yes") : this.$t("common.no")]];
            if (r.hops !== undefined && r.hops !== null) rows.push([this.$t("nodes.hops"), r.hops]);
            if (r.rtt) rows.push([this.$t("nodes.rtt"), r.rtt + " s"]);
            if (r.seconds) rows.push([this.$t("nodes.duration"), r.seconds + " s"]);
            return rows;
        },
        nsList() {
            const schema = (this.status && this.status.schema) || [];
            const parent = {};
            schema.forEach((n) => { parent[n.id] = n.parent; });
            const depth = (id) => {
                let d = 0;
                let p = parent[id];
                while (p && parent[p] !== undefined && d < 8) { d += 1; p = parent[p]; }
                return d;
            };
            return schema.map((n) => ({ ...n, depth: depth(n.id), fields: (n.fields || []) }));
        },
        editCount() {
            return Object.keys(this.edits).length;
        },
        pendingList() {
            const st = this.status;
            if (!st || !st.schema) return [];
            const out = [];
            for (const ns of this.nsList) {
                const drafts = (st.drafts || {})[ns.id] || {};
                for (const f of ns.fields) {
                    if (!(f.id in drafts) || this.hidden(f)) continue;
                    const from = this.fmtVal(f, ((st.values || {})[ns.id] || {})[f.id]);
                    const to = this.fmtVal(f, drafts[f.id]);
                    if (from === to) continue;
                    out.push({ key: ns.id + ":" + f.id, label: ns.name + " / " + f.name, from, to,
                               risk: this.riskOf(ns, f), reboot: f.flags.includes("reboot_required") });
                }
            }
            return out;
        },
    },
    mounted() {
        this.load();
    },
    beforeUnmount() {
        this.stopLog();
    },
    methods: {
        hashOk(h) {
            return HASH.test((h || "").trim().toLowerCase());
        },
        ago(t) {
            const s = Math.max(0, Date.now() / 1000 - t);
            if (s < 90) return this.$t("time.just_now");
            if (s < 5400) return this.$t("time.minutes_ago", { n: Math.round(s / 60) });
            if (s < 129600) return this.$t("time.hours_ago", { n: Math.round(s / 3600) });
            return this.$t("time.days_ago", { n: Math.round(s / 86400) });
        },
        time(t) {
            return new Date(t * 1000).toLocaleTimeString();
        },
        errText(e) {
            return e?.response?.data?.error || e?.response?.data || e?.message || String(e);
        },
        // ---- settings helpers ----
        key(ns, f) {
            return ns.id + ":" + f.id;
        },
        hidden(f) {
            return f.flags.includes("secret") || f.flags.includes("write_only") || SECRET.test(f.name || "");
        },
        riskOf(ns, f) {
            if (f.flags.includes("read_only") || this.hidden(f)) return null;
            const text = ns.name + " " + f.name;
            if (RISK_ACCESS.test(text)) return "access";
            if (RISK_RADIO.test(text)) return "radio";
            if (RISK_INTERFACE.test(ns.name) && (f.type === "bool" || f.type === "enum")) return "interface";
            return null;
        },
        stored(ns, f) {
            const st = this.status || {};
            const d = (st.drafts || {})[ns.id];
            if (d && f.id in d) return d[f.id];
            const v = (st.values || {})[ns.id];
            if (v && f.id in v) return v[f.id];
            return f.default !== undefined ? f.default : "";
        },
        cur(ns, f) {
            const k = this.key(ns, f);
            return k in this.edits ? this.edits[k] : this.stored(ns, f);
        },
        hasDraft(ns, f) {
            const d = ((this.status || {}).drafts || {})[ns.id];
            return !!(d && f.id in d);
        },
        shown(ns, f) {
            return this.fmtVal(f, this.stored(ns, f));
        },
        fmtVal(f, v) {
            if (v === undefined || v === null || v === "") return "–";
            if (Array.isArray(v)) return v.length ? v.join(", ") : "–";
            if (f.type === "enum" && f.enum_values) {
                const i = f.enum_values.indexOf(v);
                if (i >= 0 && f.enum_labels && f.enum_labels[i]) return f.enum_labels[i];
            }
            if (f.type === "bool") return v ? this.$t("common.yes") : this.$t("common.no");
            return String(v);
        },
        listText(v) {
            return Array.isArray(v) ? v.join("\n") : (v || "");
        },
        hint(f) {
            const parts = [];
            const lo = f.type === "int" ? f.min_i : f.min_f;
            const hi = f.type === "int" ? f.max_i : f.max_f;
            if (lo !== undefined || hi !== undefined) parts.push(this.$t("set.range", { lo: lo ?? "…", hi: hi ?? "…" }));
            if (f.type === "string" && f.max_len) parts.push(this.$t("set.max_bytes", { n: f.max_len }));
            if (f.type === "byteslist") parts.push(this.$t("set.list_hint", { n: f.element_size ? f.element_size * 2 : "…", max: f.max_count ?? "…" }));
            if (f.type === "bytes") parts.push(this.$t("set.hex_hint"));
            return parts.join(" · ");
        },
        setEdit(ns, f, value) {
            const k = this.key(ns, f);
            const orig = this.stored(ns, f);
            const same = Array.isArray(orig) ? this.listText(orig) === String(value).trim() : String(orig) === String(value);
            if (same) delete this.edits[k];
            else this.edits[k] = value;
            delete this.fieldErrors[k];
        },
        toWire(f, v) {
            if (f.type === "bool") return !!v;
            if (f.type === "int" || f.type === "enum" || f.type === "float") return Number(v);
            if (f.type === "byteslist") return String(v).split(/[\s,;]+/).map((s) => s.trim().toLowerCase()).filter(Boolean);
            return v;
        },
        // ---- loading ----
        async load() {
            try {
                const res = await window.axios.get("/api/v1/bindu/nodes");
                this.nodes = res.data.nodes || [];
                this.identity = res.data.identity || "";
                this.loadError = "";
            } catch (e) {
                this.loadError = this.errText(e);
            }
        },
        async addNode() {
            const h = this.newHash.trim().toLowerCase();
            this.addError = "";
            if (!this.hashOk(h)) return;
            try {
                await window.axios.post(`/api/v1/bindu/nodes/${h}/add`, { name: this.newName.trim() });
                this.newHash = "";
                this.newName = "";
                await this.load();
            } catch (e) {
                this.addError = this.errText(e);
            }
        },
        select(n) {
            this.selected = n;
            this.result = null;
            this.status = null;
            this.edits = {};
            this.fieldErrors = {};
            this.error = "";
            this.notice = "";
            this.log = [];
            this.logLast = 0;
        },
        back() {
            this.stopLog();
            this.selected = null;
            this.load();
        },
        // one radio request at a time: shows the log while it runs
        async withBusy(fn) {
            this.busy = true;
            this.error = "";
            this.notice = "";
            this.startLog();
            try {
                return await fn();
            } catch (e) {
                this.error = this.errText(e);
                return null;
            } finally {
                this.busy = false;
                await this.pollLog();
                this.stopLog();
            }
        },
        post(path, payload) {
            return window.axios.post(`/api/v1/bindu/nodes/${this.selected.hash}/${path}`, payload || {}, { timeout: 0 });
        },
        async doPing() {
            const res = await this.withBusy(() => this.post("ping"));
            if (res) this.result = res.data;
            else this.result = null;
        },
        async doStatus() {
            const res = await this.withBusy(() => this.post("status"));
            this.applyStatus(res ? res.data : null);
        },
        applyStatus(data) {
            if (!data) {
                this.result = null;
                this.status = null;
                return;
            }
            this.result = data;
            this.status = data;
            this.edits = {};
            this.fieldErrors = {};
        },
        async adopt(d) {
            const res = await this.withBusy(() => this.post("schema/adopt", { donor: d.dest }));
            if (res) this.applyStatus(res.data);
        },
        async fetchSchema() {
            if (!window.confirm(this.$t("set.confirm_fetch"))) return;
            const res = await this.withBusy(() => this.post("schema/fetch"));
            if (res) this.applyStatus(res.data);
        },
        // ---- editing ----
        async saveDraft() {
            const changes = {};
            const sent = [];
            for (const ns of this.nsList) {
                for (const f of ns.fields) {
                    const k = this.key(ns, f);
                    if (!(k in this.edits)) continue;
                    (changes[ns.id] = changes[ns.id] || {})[f.id] = this.toWire(f, this.edits[k]);
                    sent.push({ ns, f, k });
                }
            }
            if (!sent.length) return;
            const risky = sent.filter((s) => this.riskOf(s.ns, s.f));
            if (risky.length && !window.confirm(this.$t("set.confirm_risky_draft", { fields: risky.map((s) => s.f.name).join(", ") }))) return;
            const res = await this.withBusy(() => this.post("state", { changes }));
            if (!res) return;
            this.fieldErrors = {};
            const bad = new Set();
            for (const e of res.data.field_errors || []) {
                const entry = sent.find((s) => s.ns.id === e.ns && s.f.id === e.field);
                if (entry) {
                    this.fieldErrors[entry.k] = e.error;
                    bad.add(entry.k);
                }
            }
            // take over what the node accepted as drafts, without another radio round trip
            const drafts = JSON.parse(JSON.stringify(this.status.drafts || {}));
            for (const s of sent) {
                if (bad.has(s.k)) continue;
                (drafts[s.ns.id] = drafts[s.ns.id] || {})[s.f.id] = changes[s.ns.id][s.f.id];
                delete this.edits[s.k];
            }
            this.status = { ...this.status, drafts };
            if (bad.size) this.error = this.$t("set.some_rejected");
        },
        async commit() {
            const risky = this.pendingList.filter((p) => p.risk);
            const text = this.$t("set.confirm_commit", { n: this.pendingList.length })
                + (risky.length ? "\n\n" + this.$t("set.confirm_commit_risky") + "\n- " + risky.map((p) => p.label).join("\n- ") : "");
            if (!window.confirm(text)) return;
            const res = await this.withBusy(() => this.post("commit"));
            if (!res) return;
            this.notice = res.data.needs_reboot ? this.$t("set.committed_reboot") : this.$t("set.committed");
            const st = await this.withBusy(() => this.post("status"));
            if (st) this.applyStatus(st.data);
        },
        async discard() {
            if (!window.confirm(this.$t("set.confirm_discard"))) return;
            const res = await this.withBusy(() => this.post("discard"));
            if (!res) return;
            this.status = { ...this.status, drafts: {} };
            this.edits = {};
            this.notice = this.$t("set.discarded");
        },
        async forget() {
            if (!window.confirm(this.$t("nodes.confirm_remove"))) return;
            try {
                await window.axios.post(`/api/v1/bindu/nodes/${this.selected.hash}/forget`);
            } catch (e) {
                this.error = this.errText(e);
                return;
            }
            this.back();
        },
        startLog() {
            this.stopLog();
            this.logTimer = setInterval(() => this.pollLog(), 1500);
        },
        stopLog() {
            if (this.logTimer) clearInterval(this.logTimer);
            this.logTimer = null;
        },
        async pollLog() {
            if (this.logPolling) return; // no overlapping polls (they would duplicate lines)
            this.logPolling = true;
            try {
                const res = await window.axios.get("/api/v1/bindu/nodes/log", { params: { since: this.logLast } });
                const fresh = res.data.events.filter((e) => e.id > this.logLast);
                this.log.push(...fresh);
                this.logLast = Math.max(this.logLast, res.data.last);
                if (this.log.length > 200) this.log.splice(0, this.log.length - 200);
            } catch (e) { /* the log is only a bonus */ } finally {
                this.logPolling = false;
            }
        },
        onLogToggle(ev) {
            if (ev.target.open) this.pollLog();
        },
    },
};
</script>
