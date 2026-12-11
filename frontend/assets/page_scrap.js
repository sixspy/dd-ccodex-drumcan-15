window.DrumPages = window.DrumPages || {};

window.DrumPages.ScrapPage = {
  props: ["token", "active"],
  data: function () {
    return {
      rows: [],
      keyword: "",
      opened: null,
      pane: "scrap",
      mixed: [],
      isolated: [],
      indicator: null,
      baseline: null,
      notice: "",
      bad: false,
      busy: false,
      polling: null,
    };
  },
  computed: {
    shown: function () {
      return this.rows;
    },
    lampLit: function () {
      return !!(this.indicator && this.indicator.lit);
    },
    lampText: function () {
      if (!this.indicator) return "灯未取到";
      return this.indicator.lamp + " · " + this.indicator.reason;
    },
  },
  watch: {
    active: function (value) {
      if (value) this.reload();
    },
  },
  mounted: function () {
    this.reload();
  },
  methods: {
    async reload() {
      const query = [];
      if (this.keyword.trim()) query.push("keyword=" + encodeURIComponent(this.keyword.trim()));
      query.push("limit=200");
      const listing = await window.DrumApi("/api/scrap?" + query.join("&"), {}, this.token);
      if (listing.status !== 200) {
        this.notice = "废帧匣没有取到数";
        this.bad = true;
        return;
      }
      this.rows = listing.data.rows || [];
      this.indicator = listing.data.indicator || null;
      this.baseline = listing.data.baseline || null;
      const mixed = await window.DrumApi("/api/scrap/mixed?limit=200", {}, this.token);
      this.mixed = (mixed.data && mixed.data.rows) || [];
      const isolated = await window.DrumApi("/api/scrap/isolated?limit=200", {}, this.token);
      this.isolated = (isolated.data && isolated.data.rows) || [];
    },
    async act(path) {
      this.busy = true;
      const result = await window.DrumApi(path, { method: "POST" }, this.token);
      this.busy = false;
      const data = result.data || {};
      this.bad = result.status !== 200 || data.ok === false;
      this.notice = data.message || (this.bad ? "操作被拒绝" : "已完成");
      await this.reload();
    },
    async open(row) {
      const result = await window.DrumApi("/api/scrap/" + row.id, {}, this.token);
      this.opened = result.status === 200 ? result.data.row : null;
      if (result.status !== 200) {
        this.notice = (result.data && result.data.message) || "这条不是废帧";
        this.bad = true;
      }
    },
  },
  template: `
    <section class="casket">
      <div class="casket-head">
        <h2>废帧匣</h2>
        <span class="clear-lamp" :class="lampLit ? 'lit' : 'dark'">{{ lampText }}</span>
      </div>
      <p class="mono baseline" v-if="baseline">
        废帧 {{ baseline.scrap_count }}　串页 {{ baseline.cross_count }}　隔离待拆 {{ baseline.isolated_count }}　正式册 {{ baseline.folio_count }}
      </p>
      <div class="filters">
        <label>筛选 <input v-model="keyword" placeholder="原因或通道" @keyup.enter="reload" /></label>
        <button class="line" type="button" @click="reload">检索</button>
        <button class="line" type="button" :disabled="busy" @click="act('/api/scrap/probe')">台架样本 DC-SCRAP-15</button>
        <button class="line" type="button" :disabled="busy" @click="act('/api/scrap/clear')">一键清匣</button>
        <button class="line" type="button" :disabled="busy" @click="act('/api/scrap/isolate')">转隔离待拆</button>
        <button class="line" type="button" :disabled="busy" @click="act('/api/scrap/resolve')">拆清隔离</button>
      </div>
      <p v-if="notice" class="banner" :class="{ bad: bad }">{{ notice }}</p>
      <div class="pane-tabs">
        <button type="button" :class="{ on: pane === 'scrap' }" @click="pane = 'scrap'">废帧 {{ baseline ? baseline.scrap_count : 0 }}</button>
        <button type="button" :class="{ on: pane === 'cross' }" @click="pane = 'cross'">串页 {{ baseline ? baseline.cross_count : 0 }}</button>
        <button type="button" :class="{ on: pane === 'isolated' }" @click="pane = 'isolated'">隔离待拆 {{ baseline ? baseline.isolated_count : 0 }}</button>
      </div>
      <table v-if="pane === 'scrap'">
        <thead>
          <tr><th>时刻</th><th>通道</th><th>标识</th><th>序号</th><th>原因</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in shown" :key="row.id" class="scrap-row" @click="open(row)">
            <td>{{ row.wall_text }}</td>
            <td>{{ row.channel }}</td>
            <td class="mono">{{ row.arbitration_hex }}</td>
            <td class="mono">{{ row.sequence }}</td>
            <td>{{ row.summary }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="pane === 'scrap' && !shown.length">匣中没有匹配的废帧。</p>
      <table v-else-if="pane === 'cross'">
        <thead>
          <tr><th>匣号</th><th>指向册页</th><th>通道</th><th>序号</th><th>说明</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in mixed" :key="row.id" class="cross-row">
            <td class="mono">{{ row.id }}</td>
            <td class="mono">{{ row.folio_id === null ? '—' : row.folio_id }}</td>
            <td>{{ row.channel }}</td>
            <td class="mono">{{ row.sequence }}</td>
            <td>{{ row.summary }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="pane === 'cross' && !mixed.length">没有串页记录。</p>
      <table v-else-if="pane === 'isolated'">
        <thead>
          <tr><th>匣号</th><th>指向册页</th><th>通道</th><th>序号</th><th>说明</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in isolated" :key="row.id" class="cross-row">
            <td class="mono">{{ row.id }}</td>
            <td class="mono">{{ row.folio_id === null ? '—' : row.folio_id }}</td>
            <td>{{ row.channel }}</td>
            <td class="mono">{{ row.sequence }}</td>
            <td>{{ row.summary }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="pane === 'isolated' && !isolated.length">没有隔离记录。</p>
      <article v-if="opened" class="card" style="margin-top:12px">
        <h3>废帧 {{ opened.id }}</h3>
        <p v-for="hint in opened.hints" :key="hint.code">{{ hint.text }}。{{ hint.hint }}</p>
      </article>
    </section>
  `,
};
