<template>
    <div class="flex flex-col flex-1 overflow-hidden min-w-0 sm:min-w-[500px] dark:bg-zinc-950">
        <div class="overflow-y-auto p-3 space-y-3 text-gray-900 dark:text-zinc-100">
            <h1 class="text-lg font-semibold">{{ $t("nav.identities") }}</h1>

            <div v-if="restarting" class="rounded bg-yellow-100 dark:bg-yellow-950 text-yellow-900 dark:text-yellow-100 p-3 text-sm">
                {{ $t("ids.restarting") }}
            </div>

            <div class="text-sm text-gray-600 dark:text-zinc-400 space-y-1">
                <div>{{ $t("ids.intro_active") }}</div>
                <div>{{ $t("ids.intro_admin") }}</div>
                <div>{{ $t("ids.intro_switch") }}</div>
            </div>

            <div v-if="loadError" class="rounded bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-200 p-2 text-sm">{{ loadError }}</div>
            <div v-if="data && !data.can_switch" class="rounded bg-yellow-100 dark:bg-yellow-950 text-yellow-900 dark:text-yellow-100 p-2 text-sm">
                {{ $t("ids.no_switch") }}
            </div>

            <ul v-if="data" class="divide-y divide-gray-200 dark:divide-zinc-800 rounded border border-gray-200 dark:border-zinc-700">
                <li v-for="i in data.identities" :key="i.hash" class="p-3 space-y-1">
                    <div class="flex flex-wrap items-center gap-2">
                        <div class="font-semibold">{{ i.name || $t("ids.unnamed") }}</div>
                        <span v-if="i.active" class="rounded bg-green-100 dark:bg-green-950 text-green-800 dark:text-green-200 px-2 text-xs">{{ $t("ids.badge_active") }}</span>
                        <span v-if="i.verwaltung" class="rounded bg-blue-100 dark:bg-blue-950 text-blue-800 dark:text-blue-200 px-2 text-xs">{{ $t("ids.badge_admin") }}</span>
                    </div>
                    <div class="text-xs text-gray-600 dark:text-zinc-400">{{ $t("ids.identity") }}</div>
                    <div class="break-all font-mono text-xs">{{ i.hash }}</div>
                    <div class="text-xs text-gray-600 dark:text-zinc-400">{{ $t("ids.lxmf") }}</div>
                    <div class="break-all font-mono text-xs">{{ i.lxmf_address }}</div>

                    <label class="flex items-start gap-2 pt-1 text-sm">
                        <input type="checkbox" class="mt-1" :checked="i.announce_erlaubt" :disabled="busy" @change="setAnnounce(i, $event.target.checked)"/>
                        <span>
                            {{ $t("ids.allow_announce") }}
                            <span class="block text-xs text-gray-600 dark:text-zinc-400">
                                {{ i.announce_erlaubt ? $t("ids.allow_on") : $t("ids.allow_off") }}
                            </span>
                        </span>
                    </label>

                    <div class="flex flex-wrap gap-2 pt-1">
                        <button v-if="!i.active" type="button" :disabled="busy || !data.can_switch"
                                class="rounded bg-gray-600 dark:bg-zinc-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40"
                                @click="activate(i)">{{ $t("ids.use") }}</button>
                        <button v-if="!i.verwaltung" type="button" :disabled="busy" class="rounded border border-gray-400 dark:border-zinc-600 px-3 py-2 text-sm" @click="setAdmin(i)">{{ $t("ids.use_admin") }}</button>
                        <button type="button" :disabled="busy" class="rounded border border-gray-400 dark:border-zinc-600 px-3 py-2 text-sm" @click="rename(i)">{{ $t("ids.rename") }}</button>
                        <button v-if="!i.active" type="button" :disabled="busy" class="rounded border border-gray-400 dark:border-zinc-600 px-3 py-2 text-sm" @click="remove(i)">{{ $t("ids.remove") }}</button>
                    </div>
                </li>
            </ul>

            <div v-if="error" class="rounded bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-200 p-2 text-sm break-words">{{ error }}</div>

            <form class="rounded border border-gray-200 dark:border-zinc-700 p-3 space-y-2" @submit.prevent="importIdentity">
                <div class="font-semibold text-sm">{{ $t("ids.import_title") }}</div>
                <div class="text-xs text-gray-600 dark:text-zinc-400">{{ $t("ids.import_help") }}</div>
                <input ref="file" type="file" class="block w-full text-sm" @change="onFile"/>
                <textarea v-model="importText" rows="3" spellcheck="false" autocomplete="off" autocapitalize="off"
                          :placeholder="$t('ids.import_placeholder')"
                          class="w-full rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-2 text-xs font-mono"></textarea>
                <input v-model="importName" type="text" maxlength="60" :placeholder="$t('ids.name_optional')"
                       class="w-full rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-2 text-sm"/>
                <button type="submit" :disabled="busy || !importText.trim()"
                        class="rounded bg-gray-600 dark:bg-zinc-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40">{{ $t("ids.import") }}</button>
            </form>

            <form class="rounded border border-gray-200 dark:border-zinc-700 p-3 space-y-2" @submit.prevent="generate">
                <div class="font-semibold text-sm">{{ $t("ids.generate_title") }}</div>
                <input v-model="newName" type="text" maxlength="60" :placeholder="$t('ids.name_optional')"
                       class="w-full rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-2 text-sm"/>
                <button type="submit" :disabled="busy"
                        class="rounded bg-gray-600 dark:bg-zinc-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40">{{ $t("ids.generate") }}</button>
            </form>
        </div>
    </div>
</template>

<script>
export default {
    name: "IdentitiesPage",
    data() {
        return { data: null, loadError: "", error: "", busy: false, restarting: false,
                 importText: "", importName: "", newName: "" };
    },
    mounted() {
        this.load();
    },
    methods: {
        message(e) {
            return e?.response?.data?.error || e?.response?.data || e?.message || String(e);
        },
        shortName(i) {
            return i.name || i.hash.slice(0, 8);
        },
        async load() {
            try {
                this.data = (await window.axios.get("/api/v1/bindu/identities")).data;
                this.loadError = "";
            } catch (e) {
                this.loadError = this.message(e);
            }
        },
        async call(path, payload) {
            this.busy = true;
            this.error = "";
            try {
                const r = await window.axios.post(path, payload || {});
                return r.data;
            } catch (e) {
                this.error = this.message(e);
                return null;
            } finally {
                this.busy = false;
            }
        },
        onFile(event) {
            const file = event.target.files && event.target.files[0];
            if (!file) return;
            const reader = new FileReader();
            reader.onload = () => {
                const bytes = new Uint8Array(reader.result);
                let bin = "";
                bytes.forEach((b) => { bin += String.fromCharCode(b); });
                this.importText = btoa(bin);
            };
            reader.readAsArrayBuffer(file.slice(0, 1024));
        },
        async importIdentity() {
            const r = await this.call("/api/v1/bindu/identities/import", { base64: this.importText, name: this.importName });
            if (r) {
                this.importText = "";
                this.importName = "";
                if (this.$refs.file) this.$refs.file.value = "";
                await this.load();
            }
        },
        async generate() {
            const r = await this.call("/api/v1/bindu/identities/generate", { name: this.newName });
            if (r) {
                this.newName = "";
                await this.load();
            }
        },
        async setAdmin(i) {
            if (await this.call(`/api/v1/bindu/identities/${i.hash}/verwaltung`)) await this.load();
        },
        async setAnnounce(i, on) {
            if (on && !window.confirm(this.$t("ids.confirm_allow"))) {
                await this.load();
                return;
            }
            await this.call(`/api/v1/bindu/identities/${i.hash}/announce`, { erlaubt: on });
            await this.load();
        },
        async rename(i) {
            const name = window.prompt(this.$t("ids.prompt_rename"), i.name || "");
            if (name === null) return;
            if (await this.call(`/api/v1/bindu/identities/${i.hash}/rename`, { name })) await this.load();
        },
        async remove(i) {
            if (!window.confirm(this.$t("ids.confirm_remove", { name: this.shortName(i) }))) return;
            if (await this.call(`/api/v1/bindu/identities/${i.hash}/remove`)) await this.load();
        },
        async activate(i) {
            if (!window.confirm(this.$t("ids.confirm_switch", { name: this.shortName(i) }))) return;
            if (await this.call(`/api/v1/bindu/identities/${i.hash}/activate`)) {
                this.restarting = true;
                this.waitForRestart();
            }
        },
        waitForRestart() {
            let tries = 0;
            const timer = setInterval(async () => {
                tries += 1;
                try {
                    await window.axios.get("/api/v1/bindu/identities", { timeout: 2000 });
                    if (tries > 2) {
                        clearInterval(timer);
                        window.location.reload();
                    }
                } catch (e) {
                    // server is still restarting
                }
                if (tries > 60) clearInterval(timer);
            }, 1500);
        },
    },
};
</script>
