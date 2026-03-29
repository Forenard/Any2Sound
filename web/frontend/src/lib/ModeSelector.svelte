<script>
  let {
    modes      = [],
    value      = $bindable("Scottie 1"),
    fileDuration = null,
    onchange,
  } = $props();

  // ── Data ────────────────────────────────────────────────────────────────────

  const HD_ALGOS = [
    { value: "yuv_polar",   label: "YUV Polar",   desc: "振幅=輝度 / 位相=色相。ピッチシフト→色相回転" },
    { value: "rgb_bands",   label: "RGB Bands",   desc: "R|G|B を周波数帯に分割。ピッチシフト→チャンネル入れ替え" },
    { value: "yuv_full",    label: "YUV Full",    desc: "Y低帯域, U+jV高帯域。色再現精度高め" },
    { value: "raw_rgb",     label: "Raw RGB",     desc: "Re=R, Im=G, 第2帯域=B。最もダイレクト" },
    { value: "hsv_polar",   label: "HSV Polar",   desc: "YUV Polar + 彩度を第2帯域に保存" },
    { value: "dct_rows",    label: "DCT Rows",    desc: "DCT空間周波数エンコード。ブロックノイズ系グリッチ" },
    { value: "phase_only",  label: "Phase Only",  desc: "振幅一定, 位相=色。リバーブ・EQ系が強く効く" },
    { value: "wavelet",     label: "Wavelet",     desc: "Haar DWT。スケール変換系グリッチ" },
    { value: "interleaved", label: "Interleaved", desc: "2行を1フレームに。音声長1/2。ピッチシフト→行交換" },
  ];

  const HD_RESOLUTIONS = ["1080p", "720p", "480p", "mini"];

  const RES_LABELS = {
    "1080p": "1920×1080",
    "720p":  "1280×720",
    "480p":  "854×480",
    "mini":  "512×256",
  };

  // ── Derived lists ────────────────────────────────────────────────────────────

  const classic = $derived(modes.filter(m => m.group === "classic"));

  // ── State ────────────────────────────────────────────────────────────────────

  // Determine initial category from current value
  function _guessCategory(v) {
    const m = modes.find(m => m.name === v);
    return m?.group === "hd" ? "hd" : "classic";
  }

  let category = $state(_guessCategory(value));
  let hdAlgo   = $state(modes.find(m => m.name === value)?.algorithm || "yuv_polar");
  let hdRes    = $state(modes.find(m => m.name === value)?.resolution || "1080p");

  // Keep value in sync when HD sub-selectors change
  $effect(() => {
    if (category === "hd") {
      const candidate = `${hdAlgo}-${hdRes}`;
      if (modes.find(m => m.name === candidate)) {
        value = candidate;
        onchange?.(value);
      }
    }
  });

  function handleClassicChange(e) {
    value = e.target.value;
    onchange?.(value);
  }

  // ── Fill helpers ─────────────────────────────────────────────────────────────

  function fillPct(m) {
    if (fileDuration == null) return null;
    return Math.min(fileDuration / m.duration_s * 100, 999.9);
  }

  function fillRows(m) {
    if (fileDuration == null) return null;
    return Math.min(m.height, Math.floor(m.height * fileDuration / m.duration_s));
  }

  function fillLabel(m) {
    const pct = fillPct(m);
    if (pct == null) return "";
    return ` (${pct >= 100 ? "100" : pct.toFixed(1)}%)`;
  }

  const selected    = $derived(modes.find(m => m.name === value));
  const selFill     = $derived(selected ? fillPct(selected) : null);
  const selFillRows = $derived(selected ? fillRows(selected) : null);
  const fillColor   = $derived(
    selFill == null ? "" : selFill >= 100 ? "text-green-400" : "text-amber-400"
  );

  // Algo description for selected HD mode
  const selAlgoDesc = $derived(
    category === "hd" ? (HD_ALGOS.find(a => a.value === hdAlgo)?.desc ?? "") : ""
  );
</script>

<div class="space-y-2">
  <label class="label">Mode</label>

  <!-- Category pills ─────────────────────────────────────────────────── -->
  <div class="flex gap-2">
    {#each [["classic","Classic SSTV"],["hd","HD Spectrogram"]] as [cat, label]}
      <button
        type="button"
        class="px-3 py-1 rounded-full text-xs font-semibold border transition-colors
               {category === cat
                 ? 'bg-accent border-accent text-zinc-900'
                 : 'border-border text-dim hover:text-slate-300'}"
        onclick={() => (category = cat)}
      >{label}</button>
    {/each}
  </div>

  <!-- Classic SSTV ───────────────────────────────────────────────────── -->
  {#if category === "classic"}
    <select class="select" value={value} onchange={handleClassicChange}>
      <optgroup label="-- Classic SSTV (MMSSTV compatible) --">
        {#each classic.filter(m => !m.name.startsWith("FM-")) as m}
          <option value={m.name}>
            {m.name}  {m.width}×{m.height}  ~{m.duration_s}s{fillLabel(m)}
          </option>
        {/each}
      </optgroup>
      <optgroup label="-- FM HD (non-standard) --">
        {#each classic.filter(m => m.name.startsWith("FM-")) as m}
          <option value={m.name}>
            {m.name}  {m.width}×{m.height}  ~{m.duration_s}s{fillLabel(m)}
          </option>
        {/each}
      </optgroup>
    </select>
  {/if}

  <!-- HD Spectrogram ─────────────────────────────────────────────────── -->
  {#if category === "hd"}
    <div class="space-y-2">
      <!-- Algorithm selector -->
      <div>
        <label class="label text-[11px]" for="hd-algo">Algorithm</label>
        <select id="hd-algo" class="select" bind:value={hdAlgo}>
          {#each HD_ALGOS as a}
            <option value={a.value}>{a.label}</option>
          {/each}
        </select>
        {#if selAlgoDesc}
          <p class="mt-0.5 text-[11px] text-dim">{selAlgoDesc}</p>
        {/if}
      </div>

      <!-- Resolution buttons -->
      <div>
        <label class="label text-[11px]">Resolution</label>
        <div class="flex gap-1.5 flex-wrap">
          {#each HD_RESOLUTIONS as r}
            {@const m = modes.find(m2 => m2.name === `${hdAlgo}-${r}`)}
            <button
              type="button"
              class="px-3 py-1 rounded text-xs border transition-colors
                     {hdRes === r
                       ? 'bg-accent/20 border-accent text-slate-200'
                       : 'border-border text-dim hover:text-slate-300'}
                     {!m ? 'opacity-30 cursor-not-allowed' : ''}"
              disabled={!m}
              onclick={() => { if (m) hdRes = r; }}
            >
              {r}
              <span class="text-[10px] opacity-60">{RES_LABELS[r]}</span>
              {#if m && fileDuration != null}
                {@const pct = fillPct(m)}
                <span class="{pct != null && pct >= 100 ? 'text-green-400' : 'text-amber-400'} text-[10px]">
                  {pct != null ? (pct >= 100 ? "✓" : `${pct.toFixed(0)}%`) : ""}
                </span>
              {/if}
            </button>
          {/each}
        </div>
      </div>
    </div>
  {/if}

  <!-- Selected mode info ─────────────────────────────────────────────── -->
  {#if selected}
    <p class="text-xs text-dim">
      {selected.width} × {selected.height} px
      &nbsp;|&nbsp; ~{selected.duration_s} s per image
      {#if selected.color_scheme && category === "classic"}
        &nbsp;|&nbsp; {selected.color_scheme}
      {/if}
      {#if selFill != null}
        &nbsp;|&nbsp;
        <span class={fillColor}>
          {selFill >= 100
            ? `充填 100% (+${(selFill - 100).toFixed(1)}% 余り)`
            : `充填 ${selFill.toFixed(1)}% (下 ${selected.height - selFillRows} 行が黒帯)`}
        </span>
      {/if}
    </p>
  {/if}
</div>
