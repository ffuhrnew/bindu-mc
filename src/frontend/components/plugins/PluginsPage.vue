<template>
    <div class="flex flex-col flex-1 overflow-hidden min-w-0 sm:min-w-[500px] dark:bg-zinc-950">
        <div class="overflow-y-auto p-3 space-y-3 text-gray-900 dark:text-zinc-100">
            <h1 class="text-lg font-semibold">{{ $t("plug.title") }}</h1>
            <div class="text-sm text-gray-600 dark:text-zinc-400">{{ $t("plug.intro") }}</div>

            <div v-if="pending" class="rounded bg-yellow-100 dark:bg-yellow-950 text-yellow-900 dark:text-yellow-100 p-3 text-sm space-y-2">
                <div>{{ $t("plug.pending") }}</div>
                <div v-if="restarting">{{ $t("plug.restarting") }}</div>
                <button v-else-if="canRestart" type="button" class="rounded bg-yellow-600 text-white px-3 py-1" @click="restart">{{ $t("plug.restart") }}</button>
                <div v-else>{{ $t("plug.restart_manual") }}</div>
            </div>
            <div v-if="error" class="rounded bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-200 p-2 text-sm">{{ error }}</div>

            <div v-if="!plugins.length" class="text-sm">{{ $t("plug.none") }}</div>
            <ul v-else class="divide-y divide-gray-200 dark:divide-zinc-800 rounded border border-gray-200 dark:border-zinc-700">
                <li v-for="p in plugins" :key="p.name" class="p-3 space-y-1">
                    <div class="flex flex-wrap items-center gap-2">
                        <div class="font-semibold">{{ p.title }}</div>
                        <span class="text-xs text-gray-600 dark:text-zinc-400">{{ p.name }} {{ p.version }}</span>
                        <span class="rounded px-2 text-xs bg-gray-200 dark:bg-zinc-800">{{ p.source === "user" ? $t("plug.user") : $t("plug.bundled") }}</span>
                        <span v-if="p.critical" class="rounded px-2 text-xs bg-blue-100 dark:bg-blue-950 text-blue-800 dark:text-blue-200">{{ $t("plug.critical") }}</span>
                        <span v-if="p.status === 'ok'" class="rounded px-2 text-xs bg-green-100 dark:bg-green-950 text-green-800 dark:text-green-200">{{ $t("plug.running") }}</span>
                        <span v-else-if="p.status === 'error'" class="rounded px-2 text-xs bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-200">{{ $t("plug.failed") }}</span>
                        <span v-else class="rounded px-2 text-xs bg-gray-200 dark:bg-zinc-800">{{ $t("plug.off") }}</span>
                    </div>
                    <div v-if="p.description" class="text-sm text-gray-600 dark:text-zinc-400">{{ p.description }}</div>
                    <div v-if="p.error" class="font-mono text-xs text-red-700 dark:text-red-300 break-all">{{ p.error }}</div>
                    <div class="flex gap-2 pt-1">
                        <button type="button" class="rounded px-3 py-1 text-sm border border-gray-300 dark:border-zinc-600" :disabled="busy" @click="toggle(p)">
                            {{ wanted(p) ? $t("plug.disable") : $t("plug.enable") }}
                        </button>
                        <button v-if="p.source === 'user'" type="button" class="rounded px-3 py-1 text-sm border border-red-300 text-red-700 dark:text-red-300" :disabled="busy" @click="remove(p)">
                            {{ $t("plug.remove") }}
                        </button>
                    </div>
                </li>
            </ul>

            <div class="rounded border border-gray-200 dark:border-zinc-700 p-3 space-y-2">
                <div class="font-semibold">{{ $t("plug.install") }}</div>
                <div class="text-sm text-gray-600 dark:text-zinc-400">{{ $t("plug.install_help") }}</div>
                <input ref="file" type="file" accept=".zip" class="text-sm" :disabled="busy"/>
                <div><button type="button" class="rounded bg-blue-600 text-white px-3 py-1 text-sm disabled:opacity-50" :disabled="busy" @click="upload">{{ $t("plug.upload") }}</button></div>
                <div class="text-xs text-gray-600 dark:text-zinc-400">{{ $t("plug.warning") }}</div>
            </div>
        </div>
    </div>
</template>

<script>
import axios from "axios";

export default {
    name: "PluginsPage",
    data() {
        return { plugins: [], pending: false, canRestart: false, restarting: false, busy: false, error: "", changed: {} };
    },
    mounted() {
        this.load();
    },
    methods: {
        async load() {
            try {
                const r = (await axios.get("/api/v1/plugins")).data;
                this.plugins = r.plugins;
                this.pending = r.pending_restart;
                this.canRestart = r.can_restart;
                this.error = "";
            } catch (e) {
                this.error = this.msg(e);
            }
        },
        msg(e) {
            return (e.response && e.response.data && e.response.data.error) || e.message;
        },
        // gewuenschter Zustand (nach Klick, vor Neustart) – sonst der laufende
        wanted(p) {
            return p.name in this.changed ? this.changed[p.name] : p.enabled;
        },
        async toggle(p) {
            const want = !this.wanted(p);
            if (!want && p.critical && !confirm(this.$t("plug.confirm_critical"))) return;
            await this.call(async () => {
                await axios.post("/api/v1/plugins/" + p.name + "/enabled", { enabled: want });
                this.changed = { ...this.changed, [p.name]: want };
            });
        },
        async remove(p) {
            if (!confirm(this.$t("plug.confirm_remove", { name: p.title }))) return;
            await this.call(() => axios.delete("/api/v1/plugins/" + p.name));
        },
        async upload() {
            const f = this.$refs.file.files[0];
            if (!f) return;
            const form = new FormData();
            form.append("file", f);
            await this.call(async () => {
                await axios.post("/api/v1/plugins/install", form);
                this.$refs.file.value = "";
            });
        },
        async call(fn) {
            this.busy = true;
            this.error = "";
            try {
                await fn();
                await this.load();
                this.pending = true;
            } catch (e) {
                this.error = this.msg(e);
            } finally {
                this.busy = false;
            }
        },
        async restart() {
            try {
                await axios.post("/api/v1/plugins/restart");
            } catch (e) {
                this.error = this.msg(e);
                return;
            }
            this.restarting = true;
            const wait = async () => {
                try {
                    await axios.get("/api/v1/plugins", { timeout: 2000 });
                    window.location.reload();
                } catch (e) {
                    setTimeout(wait, 2000);
                }
            };
            setTimeout(wait, 4000);
        },
    },
};
</script>
