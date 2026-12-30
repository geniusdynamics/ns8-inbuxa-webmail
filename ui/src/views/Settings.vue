<!--
  Copyright (C) 2026 Genius Dynamics
  SPDX-License-Identifier: GPL-3.0-or-later
-->
<template>
  <cv-grid fullWidth>
    <cv-row>
      <cv-column class="page-title">
        <h2>{{ $t("settings.title") }}</h2>
      </cv-column>
    </cv-row>
    <cv-row>
      <cv-column>
        <NsInlineNotification
          kind="info"
          :title="$t('settings.compatibility')"
          :description="$t('settings.jmap_only')"
          :showCloseButton="false"
        />
        <p class="links">
          <cv-link
            v-if="adminUrl"
            :href="adminUrl"
            target="_blank"
            rel="noopener noreferrer"
          >
            {{ $t("settings.open_admin") }}
          </cv-link>
          <cv-link
            href="https://github.com/geniusdynamics/gen-workspace"
            target="_blank"
            rel="noopener noreferrer"
          >
            {{ $t("settings.workspace_docs") }}
          </cv-link>
        </p>
        <NsInlineNotification
          v-if="error"
          kind="error"
          :title="$t('error.error')"
          :description="error"
          :showCloseButton="false"
        />
        <cv-tile light>
          <cv-skeleton-text v-if="loading" :paragraph="true" />
          <cv-form v-else-if="form" @submit.prevent="save">
            <section>
              <h3>{{ $t("settings.web") }}</h3>
              <NsTextInput
                v-for="field in ['host', 'app_name']"
                :key="field"
                v-model.trim="form[field]"
                :label="$t('settings.' + field)"
                :invalid-message="errors[field]"
                :disabled="saving"
              />
              <NsToggle
                v-for="field in ['lets_encrypt', 'http2https']"
                :key="field"
                v-model="form[field]"
                :label="$t('settings.' + field)"
                :disabled="saving"
              />
            </section>
            <section>
              <h3>{{ $t("settings.provider") }}</h3>
              <cv-select
                v-model="form.server_mode"
                :label="$t('settings.server_mode')"
                :disabled="saving"
              >
                <cv-select-option value="discovered">
                  {{ $t("settings.discovered") }}
                </cv-select-option>
                <cv-select-option value="manual">
                  {{ $t("settings.manual") }}
                </cv-select-option>
              </cv-select>
              <template v-if="form.server_mode === 'discovered'">
                <cv-select
                  v-model="form.mail_server"
                  :label="$t('settings.mail_server')"
                  :disabled="saving || discovering"
                >
                  <cv-select-option value="">
                    {{ $t("settings.select_provider") }}
                  </cv-select-option>
                  <cv-select-option
                    v-if="form.mail_server && !selected"
                    :value="form.mail_server"
                  >
                    {{ form.mail_server }}
                  </cv-select-option>
                  <cv-select-option
                    v-for="item in providers"
                    :key="item.module_uuid"
                    :value="item.module_uuid"
                  >
                    {{ item.label }} — {{ item.domain || item.url }}
                  </cv-select-option>
                </cv-select>
                <p v-if="selected">{{ selected.url }}</p>
                <p v-else-if="!discovering && !providers.length">
                  {{ $t("settings.no_providers") }}
                </p>
                <p v-if="errors.mail_server" class="field-error">
                  {{ errors.mail_server }}
                </p>
              </template>
              <NsTextInput
                v-else
                v-model.trim="form.mail_server_url"
                :label="$t('settings.mail_server_url')"
                :invalid-message="errors.mail_server_url"
                :disabled="saving"
              />
              <NsTextInput
                v-for="field in ['admin_url', 'oauth_client_id']"
                :key="field"
                v-model.trim="form[field]"
                :label="$t('settings.' + field)"
                :invalid-message="errors[field]"
                :disabled="saving"
              />
              <p>{{ $t("settings.oauth_help", { instance: instanceName }) }}</p>
              <p>{{ $t("settings.routing_help") }}</p>
              <fieldset v-for="(row, index) in routes" :key="row.id">
                <legend>
                  {{ $t("settings.domain_route", { index: index + 1 }) }}
                </legend>
                <NsTextInput
                  v-for="field in ['domain', 'url', 'adminUrl']"
                  :key="field"
                  v-model.trim="row[field]"
                  :label="$t('settings.route_' + field)"
                  :disabled="saving"
                />
                <NsButton
                  kind="ghost"
                  type="button"
                  :disabled="saving"
                  @click="routes.splice(index, 1)"
                >
                  {{ $t("settings.remove_route") }}
                </NsButton>
              </fieldset>
              <p v-if="errors.mail_servers" class="field-error">
                {{ errors.mail_servers }}
              </p>
              <NsButton
                kind="tertiary"
                type="button"
                :disabled="saving"
                @click="addRoute()"
              >
                {{ $t("settings.add_route") }}
              </NsButton>
            </section>
            <section>
              <h3>{{ $t("settings.features") }}</h3>
              <NsToggle
                v-for="field in ['administration', 'image_proxy']"
                :key="field"
                v-model="form[field]"
                :label="$t('settings.' + field)"
                :disabled="saving"
              />
              <NsTextInput
                v-model.trim="form.push_url"
                :label="$t('settings.push_url')"
                :invalid-message="errors.push_url"
                :disabled="saving"
              />
            </section>
            <section>
              <h3>{{ $t("settings.advanced") }}</h3>
              <cv-select
                v-model="form.session_backend"
                :label="$t('settings.session_backend')"
                :disabled="saving"
              >
                <cv-select-option value="memory">
                  {{ $t("settings.memory_sessions") }}
                </cv-select-option>
                <cv-select-option value="cookie">
                  {{ $t("settings.cookie_sessions") }}
                </cv-select-option>
              </cv-select>
              <NsTextInput
                v-if="form.session_backend === 'cookie'"
                v-model.trim="form.public_host"
                :label="$t('settings.public_host')"
                :helper-text="$t('settings.public_host_help')"
                :invalid-message="errors.public_host"
                :disabled="saving"
              />
              <NsTextInput
                v-for="field in ['session_ttl', 'max_upload_bytes']"
                :key="field"
                v-model.number="form[field]"
                type="number"
                min="1"
                :label="$t('settings.' + field)"
                :invalid-message="errors[field]"
                :disabled="saving"
              />
              <cv-select
                v-model="form.secure_cookies"
                :label="$t('settings.secure_cookies')"
                :disabled="saving"
              >
                <cv-select-option value="auto">{{
                  $t("settings.auto")
                }}</cv-select-option>
                <cv-select-option value="1">{{
                  $t("settings.enabled")
                }}</cv-select-option>
                <cv-select-option value="0">{{
                  $t("settings.disabled")
                }}</cv-select-option>
              </cv-select>
              <NsToggle
                v-model="form.immutable"
                :label="$t('settings.immutable')"
                :disabled="saving"
              />
              <cv-text-area
                v-model="policy"
                :label="$t('settings.settings_policy')"
                :invalid-message="errors.settings_policy"
                :disabled="saving"
              />
            </section>
            <NsInlineNotification
              v-if="saved"
              kind="success"
              :title="$t('settings.saved')"
              :showCloseButton="false"
            />
            <NsButton
              kind="primary"
              type="submit"
              :icon="Save20"
              :loading="saving"
              :disabled="saving"
            >
              {{ $t("settings.save") }}
            </NsButton>
          </cv-form>
        </cv-tile>
      </cv-column>
    </cv-row>
  </cv-grid>
</template>

<script>
import { mapState } from "vuex";
import {
  IconService,
  PageTitleService,
  QueryParamService,
  TaskService,
  UtilService,
} from "@nethserver/ns8-ui-lib";

const fields = [
  "host",
  "app_name",
  "lets_encrypt",
  "http2https",
  "server_mode",
  "mail_server",
  "mail_server_url",
  "admin_url",
  "oauth_client_id",
  "administration",
  "image_proxy",
  "push_url",
  "session_ttl",
  "session_backend",
  "public_host",
  "max_upload_bytes",
  "secure_cookies",
  "immutable",
];

export default {
  name: "Settings",
  mixins: [
    TaskService,
    IconService,
    UtilService,
    QueryParamService,
    PageTitleService,
  ],
  pageTitle() {
    return this.$t("settings.title") + " - " + this.appName;
  },
  data() {
    return {
      q: { page: "settings" },
      urlCheckInterval: null,
      form: null,
      providers: [],
      routes: [],
      policy: "",
      effectiveAdminUrl: "",
      loading: true,
      discovering: true,
      saving: false,
      saved: false,
      error: "",
      errors: {},
    };
  },
  computed: {
    ...mapState(["instanceName", "core", "appName"]),
    selected() {
      return (
        this.form &&
        this.providers.find(
          (provider) => provider.module_uuid === this.form.mail_server
        )
      );
    },
    adminUrl() {
      return this.selected?.adminUrl || this.effectiveAdminUrl;
    },
  },
  created() {
    this.loadConfiguration();
    this.runTask(
      "get-defaults",
      {},
      (output) => {
        this.providers = output.mail_servers;
        this.discovering = false;
      },
      () => {
        this.discovering = false;
      }
    );
  },
  beforeRouteEnter(to, from, next) {
    next((vm) => {
      vm.watchQueryData(vm);
      vm.urlCheckInterval = vm.initUrlBindingForApp(vm, vm.q.page);
    });
  },
  beforeRouteLeave(to, from, next) {
    clearInterval(this.urlCheckInterval);
    next();
  },
  methods: {
    async runTask(action, data, completed, failed) {
      const eventId = this.getUuid();
      const root = this.core.$root;
      const events = ["completed", "aborted", "validation-failed"].map(
        (state) => `${action}-${state}-${eventId}`
      );
      const clear = () => events.forEach((event) => root.$off(event));
      root.$once(events[0], (context, result) => {
        clear();
        completed(result.output);
      });
      root.$once(events[1], () => {
        clear();
        failed();
      });
      root.$once(events[2], (errors) => {
        clear();
        failed(errors);
      });
      try {
        await this.createModuleTaskForApp(this.instanceName, {
          action,
          data,
          extra: {
            eventId,
            title: this.$t("action." + action),
            isNotificationHidden: action !== "configure-module",
          },
        });
      } catch {
        clear();
        failed();
      }
    },
    loadConfiguration() {
      this.loading = true;
      this.runTask(
        "get-configuration",
        {},
        (output) => {
          this.form = Object.fromEntries(
            fields.map((field) => [field, output[field]])
          );
          this.effectiveAdminUrl = output.effective_admin_url;
          this.routes = [];
          output.mail_servers.forEach((row) => this.addRoute(row));
          this.policy = JSON.stringify(output.settings_policy, null, 2);
          this.loading = false;
        },
        () => {
          this.error = this.$t("error.cannot_retrieve_configuration");
          this.loading = false;
        }
      );
    },
    addRoute(row = {}) {
      this.routes.push({
        domain: "",
        url: "",
        adminUrl: "",
        ...row,
        id: this.getUuid(),
      });
    },
    save() {
      this.errors = {};
      this.error = "";
      this.saved = false;
      let settingsPolicy;
      try {
        settingsPolicy = JSON.parse(this.policy || "{}");
        if (
          !settingsPolicy ||
          typeof settingsPolicy !== "object" ||
          Array.isArray(settingsPolicy)
        ) {
          throw new Error();
        }
      } catch {
        this.errors = { settings_policy: this.$t("settings.invalid_policy") };
        return;
      }
      const data = {
        ...this.form,
        public_host:
          this.form.session_backend === "cookie" ? this.form.public_host : "",
        settings_policy: settingsPolicy,
        mail_servers: this.routes.map(({ domain, url, adminUrl }) => ({
          domain,
          url,
          ...(adminUrl ? { adminUrl } : {}),
        })),
      };
      this.saving = true;
      this.runTask(
        "configure-module",
        data,
        () => {
          this.saving = false;
          this.saved = true;
          this.loadConfiguration();
        },
        (errors) => {
          this.saving = false;
          this.error = this.$t(
            errors?.length ? "error.validation_error" : "error.generic_error"
          );
          this.errors = Object.fromEntries(
            (errors || []).map(({ parameter, error }) => {
              const key = "settings." + error;
              return [
                parameter,
                this.$te(key, "en")
                  ? this.$t(key)
                  : this.$t("settings.invalid_field"),
              ];
            })
          );
        }
      );
    },
  },
};
</script>

<style scoped lang="scss">
@import "../styles/carbon-utils";

section,
fieldset {
  margin-bottom: $spacing-07;
}
h3,
p,
legend {
  margin-bottom: $spacing-04;
}
.links {
  display: flex;
  gap: $spacing-05;
  flex-wrap: wrap;
  margin: $spacing-05 0;
}
.field-error {
  color: $support-01;
}
</style>
