<template>
    <div class="flex flex-col flex-1 overflow-hidden min-w-0 sm:min-w-[500px] dark:bg-zinc-950">
        <div class="overflow-y-auto p-3 space-y-3 text-gray-900 dark:text-zinc-100">
            <h1 class="text-lg font-semibold">Identitäten</h1>

            <div v-if="restarting" class="rounded bg-yellow-100 dark:bg-yellow-950 text-yellow-900 dark:text-yellow-100 p-3 text-sm">
                Neustart mit der gewählten Identity … die Seite lädt gleich von selbst neu.
            </div>

            <div class="text-sm text-gray-600 dark:text-zinc-400">
                „Aktiv“ ist die Identity für Chat und eigenen Node (eigene LXMF- und Node-Adresse). Sie darf nur auf einem Server gleichzeitig laufen.
                „Verwaltung“ ist die Identity, mit der sich der Nodes-Tab bei Nodes ausweist. Sie sendet sonst nichts und kann unabhängig von der aktiven gewählt werden.
                Beim Wechseln der aktiven Identity startet Bindu MC neu.
                Die Schlüssel bleiben auf diesem Gerät und lassen sich nicht über die Seite herunterladen.
            </div>

            <div v-if="loadError" class="rounded bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-200 p-2 text-sm">{{ loadError }}</div>
            <div v-if="data && !data.can_switch" class="rounded bg-yellow-100 dark:bg-yellow-950 text-yellow-900 dark:text-yellow-100 p-2 text-sm">
                Die laufende Identity wurde beim Start fest vorgegeben. Wechseln ist hier nicht möglich, Anlegen und Importieren schon.
            </div>

            <ul v-if="data" class="divide-y divide-gray-200 dark:divide-zinc-800 rounded border border-gray-200 dark:border-zinc-700">
                <li v-for="i in data.identities" :key="i.hash" class="p-3 space-y-1">
                    <div class="flex items-center gap-2">
                        <div class="font-semibold">{{ i.name || "(ohne Namen)" }}</div>
                        <span v-if="i.active" class="rounded bg-green-100 dark:bg-green-950 text-green-800 dark:text-green-200 px-2 text-xs">aktiv (Chat, Node)</span>
                        <span v-if="i.verwaltung" class="rounded bg-blue-100 dark:bg-blue-950 text-blue-800 dark:text-blue-200 px-2 text-xs">Verwaltung</span>
                    </div>
                    <div class="text-xs text-gray-600 dark:text-zinc-400">Identity</div>
                    <div class="break-all font-mono text-xs">{{ i.hash }}</div>
                    <div class="text-xs text-gray-600 dark:text-zinc-400">LXMF-Adresse</div>
                    <div class="break-all font-mono text-xs">{{ i.lxmf_address }}</div>

                    <label class="flex items-start gap-2 pt-1 text-sm">
                        <input type="checkbox" class="mt-1" :checked="i.announce_erlaubt" :disabled="busy" @change="setAnnounce(i, $event.target.checked)"/>
                        <span>
                            Announces erlauben
                            <span class="block text-xs text-gray-600 dark:text-zinc-400">
                                {{ i.announce_erlaubt ? "Diese Identity darf sich im Netz melden (Chat-Adresse, Anrufe, eigener Node)." : "Gesperrt: Diese Identity sendet nichts, auch nicht als Antwort auf Pfadanfragen. Richtig für Identities, mit denen nur Nodes verwaltet werden." }}
                            </span>
                        </span>
                    </label>

                    <div class="flex flex-wrap gap-2 pt-1">
                        <button v-if="!i.active" type="button" :disabled="busy || !data.can_switch"
                                class="rounded bg-gray-600 dark:bg-zinc-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40"
                                @click="activate(i)">Verwenden</button>
                        <button v-if="!i.verwaltung" type="button" :disabled="busy" class="rounded border border-gray-400 dark:border-zinc-600 px-3 py-2 text-sm" @click="setAdmin(i)">Für Node-Verwaltung nutzen</button>
                        <button type="button" :disabled="busy" class="rounded border border-gray-400 dark:border-zinc-600 px-3 py-2 text-sm" @click="rename(i)">Umbenennen</button>
                        <button v-if="!i.active" type="button" :disabled="busy" class="rounded border border-gray-400 dark:border-zinc-600 px-3 py-2 text-sm" @click="remove(i)">Entfernen</button>
                    </div>
                </li>
            </ul>

            <div v-if="error" class="rounded bg-red-100 dark:bg-red-950 text-red-800 dark:text-red-200 p-2 text-sm break-words">{{ error }}</div>

            <form class="rounded border border-gray-200 dark:border-zinc-700 p-3 space-y-2" @submit.prevent="importIdentity">
                <div class="font-semibold text-sm">Vorhandene Identity einbinden</div>
                <div class="text-xs text-gray-600 dark:text-zinc-400">
                    Entweder die Identity-Datei wählen (64 Byte, z. B. die von bindu oder aus <span class="font-mono">rnid</span>) oder den Schlüssel als Base64 einfügen.
                </div>
                <input ref="file" type="file" class="block w-full text-sm" @change="onFile"/>
                <textarea v-model="importText" rows="3" spellcheck="false" autocomplete="off" autocapitalize="off"
                          placeholder="Base64 des Schlüssels"
                          class="w-full rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-2 text-xs font-mono"></textarea>
                <input v-model="importName" type="text" maxlength="60" placeholder="Name (optional)"
                       class="w-full rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-2 text-sm"/>
                <button type="submit" :disabled="busy || !importText.trim()"
                        class="rounded bg-gray-600 dark:bg-zinc-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40">Einbinden</button>
            </form>

            <form class="rounded border border-gray-200 dark:border-zinc-700 p-3 space-y-2" @submit.prevent="generate">
                <div class="font-semibold text-sm">Neue Identity erzeugen</div>
                <input v-model="newName" type="text" maxlength="60" placeholder="Name (optional)"
                       class="w-full rounded border border-gray-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2 py-2 text-sm"/>
                <button type="submit" :disabled="busy"
                        class="rounded bg-gray-600 dark:bg-zinc-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40">Erzeugen</button>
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
            if (on && !window.confirm("Diese Identity darf danach announcen und ist im Netz sichtbar. Wirklich erlauben?")) {
                await this.load();
                return;
            }
            await this.call(`/api/v1/bindu/identities/${i.hash}/announce`, { erlaubt: on });
            await this.load();
        },
        async rename(i) {
            const name = window.prompt("Neuer Name", i.name || "");
            if (name === null) return;
            if (await this.call(`/api/v1/bindu/identities/${i.hash}/rename`, { name })) await this.load();
        },
        async remove(i) {
            if (!window.confirm(`Identity ${i.name || i.hash.slice(0, 8)} aus der Liste entfernen?\nDie Schlüsseldatei wird nur in den Ordner „entfernt“ verschoben.`)) return;
            if (await this.call(`/api/v1/bindu/identities/${i.hash}/remove`)) await this.load();
        },
        async activate(i) {
            if (!window.confirm(`Zu ${i.name || i.hash.slice(0, 8)} wechseln?\nBindu MC startet dabei neu, Chats der anderen Identity bleiben erhalten.`)) return;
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
                    // Server startet noch
                }
                if (tries > 60) clearInterval(timer);
            }, 1500);
        },
    },
};
</script>
