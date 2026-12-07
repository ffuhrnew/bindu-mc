<template>
    <div class="flex flex-col flex-1 overflow-hidden min-w-0 sm:min-w-[500px] dark:bg-zinc-950">
        <div class="overflow-y-auto p-3 space-y-3 text-gray-900 dark:text-zinc-100">

            <!-- Liste -->
            <template v-if="!selected">
                <h1 class="text-lg font-semibold">Nodes</h1>

                <div class="rounded border border-gray-200 dark:border-zinc-700 p-3 text-sm space-y-1">
                    <div class="font-semibold">Deine Identity</div>
                    <div class="break-all font-mono text-xs">{{ identity || "…" }}</div>
                    <div class="text-gray-600 dark:text-zinc-400">
                        Diese Identity muss in der Allow-Liste des Nodes stehen, sonst antwortet er nicht.
                    </div>
                </div>

                <form class="rounded border border-gray-200 dark:border-zinc-700 p-3 space-y-2" @submit.prevent="addNode">
                    <div class="font-semibold text-sm">Node hinzufügen</div>
                    <input v-model="newHash" type="text" inputmode="latin" autocapitalize="off" autocomplete="off" spellcheck="false"
                           placeholder="Hash (32 Zeichen)" class="w-full rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-2 text-sm font-mono"/>
                    <input v-model="newName" type="text" placeholder="Name (optional)" maxlength="60"
                           class="w-full rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-2 text-sm"/>
                    <button type="submit" :disabled="!hashOk(newHash)"
                            class="rounded bg-gray-600 dark:bg-zinc-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40">Hinzufügen</button>
                    <div v-if="addError" class="text-sm text-red-600 dark:text-red-400">{{ addError }}</div>
                </form>

                <div v-if="loadError" class="rounded bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-200 p-2 text-sm">{{ loadError }}</div>
                <div v-if="nodes.length === 0 && !loadError" class="text-sm text-gray-600 dark:text-zinc-400">Noch keine Nodes. Füge oben einen per Hash hinzu.</div>

                <ul class="divide-y divide-gray-200 dark:divide-zinc-800 rounded border border-gray-200 dark:border-zinc-700">
                    <li v-for="n in nodes" :key="n.hash">
                        <button type="button" class="w-full text-left p-3 hover:bg-gray-50 dark:hover:bg-zinc-900" @click="select(n)">
                            <div class="font-semibold">{{ n.name || n.hash.slice(0, 8) }}</div>
                            <div class="text-xs text-gray-600 dark:text-zinc-400 font-mono truncate">{{ n.hash }}</div>
                            <div v-if="n.last" class="text-xs text-gray-500 dark:text-zinc-500">zuletzt erreicht {{ ago(n.last) }}</div>
                        </button>
                    </li>
                </ul>
            </template>

            <!-- Detail -->
            <template v-else>
                <button type="button" class="text-sm text-blue-600 dark:text-blue-400" @click="back">← Alle Nodes</button>
                <div>
                    <h1 class="text-lg font-semibold">{{ selected.name || selected.hash.slice(0, 8) }}</h1>
                    <div class="break-all font-mono text-xs text-gray-600 dark:text-zinc-400">{{ selected.hash }}</div>
                </div>

                <div class="flex flex-wrap gap-2">
                    <button type="button" :disabled="busy" class="rounded bg-gray-600 dark:bg-zinc-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40" @click="doPing">Verbindung testen</button>
                    <button type="button" :disabled="busy" class="rounded bg-gray-600 dark:bg-zinc-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40" @click="doStatus">Status laden</button>
                    <button type="button" :disabled="busy" class="rounded border border-gray-400 dark:border-zinc-600 px-3 py-2 text-sm" @click="forget">Entfernen</button>
                </div>

                <div v-if="busy" class="text-sm text-gray-600 dark:text-zinc-400">Läuft … über Funk kann das bis zu einer Minute dauern.</div>
                <div v-if="error" class="rounded bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-200 p-2 text-sm break-words">{{ error }}</div>

                <div v-if="result" class="rounded border border-gray-200 dark:border-zinc-700 divide-y divide-gray-200 dark:divide-zinc-800 text-sm">
                    <div v-for="row in rows" :key="row[0]" class="flex justify-between gap-3 p-2">
                        <span class="text-gray-600 dark:text-zinc-400">{{ row[0] }}</span>
                        <span class="text-right break-all">{{ row[1] }}</span>
                    </div>
                </div>
                <div v-if="result && result.schema_missing" class="text-sm text-gray-600 dark:text-zinc-400">
                    Die Einstellungen dieses Nodes sind noch nicht geladen. Das Anzeigen und Ändern folgt in einem späteren Schritt.
                </div>

                <details class="rounded border border-gray-200 dark:border-zinc-700 p-2 text-xs" @toggle="onLogToggle">
                    <summary class="cursor-pointer text-sm">Protokoll</summary>
                    <div v-if="log.length === 0" class="pt-2 text-gray-500">Noch nichts.</div>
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

export default {
    name: "NodesPage",
    data() {
        return {
            nodes: [], identity: "", loadError: "",
            newHash: "", newName: "", addError: "",
            selected: null, busy: false, error: "", result: null,
            log: [], logLast: 0, logTimer: null,
        };
    },
    computed: {
        rows() {
            const r = this.result;
            if (!r) return [];
            const info = r.info || {};
            const rows = [["Firmware", info.firmware ?? "?"], ["Schema-Version", info.schema_version ?? "?"],
                          ["Neustart nötig", info.needs_reboot ? "ja" : "nein"]];
            if (r.hops !== undefined && r.hops !== null) rows.push(["Hops", r.hops]);
            if (r.rtt) rows.push(["Umlaufzeit", r.rtt + " s"]);
            if (r.seconds) rows.push(["Dauer", r.seconds + " s"]);
            return rows;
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
            if (s < 90) return "gerade eben";
            if (s < 5400) return "vor " + Math.round(s / 60) + " Min.";
            if (s < 129600) return "vor " + Math.round(s / 3600) + " Std.";
            return "vor " + Math.round(s / 86400) + " Tagen";
        },
        time(t) {
            return new Date(t * 1000).toLocaleTimeString();
        },
        errText(e) {
            return e?.response?.data?.error || e?.response?.data || e?.message || String(e);
        },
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
            this.error = "";
            this.log = [];
            this.logLast = 0;
        },
        back() {
            this.stopLog();
            this.selected = null;
            this.load();
        },
        async run(path) {
            this.busy = true;
            this.error = "";
            this.startLog();
            try {
                const res = await window.axios.post(`/api/v1/bindu/nodes/${this.selected.hash}/${path}`);
                this.result = res.data;
            } catch (e) {
                this.result = null;
                this.error = this.errText(e);
            } finally {
                this.busy = false;
                await this.pollLog();
                this.stopLog();
            }
        },
        doPing() {
            return this.run("ping");
        },
        doStatus() {
            return this.run("status");
        },
        async forget() {
            if (!window.confirm("Node aus der Liste entfernen?")) return;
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
            if (this.logPolling) return; // keine überlappenden Abfragen (sonst doppelte Zeilen)
            this.logPolling = true;
            try {
                const res = await window.axios.get("/api/v1/bindu/nodes/log", { params: { since: this.logLast } });
                const fresh = res.data.events.filter((e) => e.id > this.logLast);
                this.log.push(...fresh);
                this.logLast = Math.max(this.logLast, res.data.last);
                if (this.log.length > 200) this.log.splice(0, this.log.length - 200);
            } catch (e) { /* Protokoll ist nur Beiwerk */ } finally {
                this.logPolling = false;
            }
        },
        onLogToggle(ev) {
            if (ev.target.open) this.pollLog();
        },
    },
};
</script>
