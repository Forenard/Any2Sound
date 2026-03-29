<script>
  import { onMount } from "svelte";
  import ModeSelector   from "./lib/ModeSelector.svelte";
  import FileUpload     from "./lib/FileUpload.svelte";
  import ProgressBar    from "./lib/ProgressBar.svelte";
  import WaveformPlayer from "./lib/WaveformPlayer.svelte";
  import { fetchModes, submitJob, watchJob, resultUrl, cancelJob, deleteJob } from "./lib/api.js";

  // ── shared state ────────────────────────────────────────────────────────────
  let modes      = $state([]);
  let activeTab  = $state("encode");   // "encode" | "decode"

  onMount(async () => {
    modes = await fetchModes();
  });

  // ── encode panel ─────────────────────────────────────────────────────────────
  let encFile          = $state(null);
  let encJob           = $state(null);
  let encResultUrl     = $state(null);
  let encJobId         = $state(null);
  let encMode          = $state("Scottie 1");
  let encSampleRate    = $state(48000);
  let encVideoDuration = $state(null);   // seconds, set when file is video

  // encode dimensions (derived from mode + SR)
  let encModeInfo    = $derived(modes.find(m => m.name === encMode) ?? null);
  let encFileIsVideo = $derived(encFile?.type?.startsWith("video/") ?? false);

  // Read video duration when a video file is uploaded
  $effect(() => {
    if (!encFile || !encFileIsVideo) { encVideoDuration = null; return; }
    const url = URL.createObjectURL(encFile);
    const v = document.createElement("video");
    v.onloadedmetadata = () => { encVideoDuration = v.duration; URL.revokeObjectURL(url); };
    v.onerror          = () => { encVideoDuration = null;       URL.revokeObjectURL(url); };
    v.src = url;
  });

  async function startEncode() {
    if (!encFile) return;
    encJob = { status: "running", progress: 0, message: "Uploading..." };
    encResultUrl = null;
    try {
      encJobId = await submitJob(
        "encode", encFile, encMode, { sampleRate: encSampleRate },
        (pct) => { encJob = { status: "running", progress: pct * 5, message: `Uploading... ${(pct * 100).toFixed(0)}%` }; }
      );
      watchJob(encJobId, (update) => {
        encJob = update;
        if (update.status === "done") encResultUrl = resultUrl(encJobId);
      });
    } catch (e) {
      encJob = { status: "error", progress: 0, message: e.message };
    }
  }

  function resetEncode() {
    if (encJobId) deleteJob(encJobId);
    encFile = null; encJob = null; encResultUrl = null; encJobId = null;
  }

  // ── decode panel ─────────────────────────────────────────────────────────────
  let decFile           = $state(null);
  let decJob            = $state(null);
  let decResultUrl      = $state(null);
  let decJobId          = $state(null);
  let decAutoMode       = $state(false);
  let decMode           = $state("Scottie 1");
  let decSampleRate     = $state(48000);
  let decFileDuration   = $state(null);   // seconds, from Audio API
  let decAsVideo        = $state(false);
  let decFps            = $state(30);
  let decResultIsVideo  = $state(false);

  // read actual duration of the uploaded audio file
  $effect(() => {
    if (!decFile) { decFileDuration = null; return; }
    const url = URL.createObjectURL(decFile);
    const a = new Audio();
    a.onloadedmetadata = () => { decFileDuration = a.duration; URL.revokeObjectURL(url); };
    a.onerror          = () => { decFileDuration = null;       URL.revokeObjectURL(url); };
    a.src = url;
  });

  // decode dimensions
  let decModeInfo = $derived(decAutoMode ? null : (modes.find(m => m.name === decMode) ?? null));

  // samples the decoder expects for one full image at decSampleRate
  let decExpectedSamples = $derived(
    decModeInfo ? Math.round(decModeInfo.duration_s * decSampleRate) : null
  );

  // how many rows will be filled given the actual file
  // fill_rows = height × (file_duration / mode_duration_s)
  // Note: this assumes file_SR == decSampleRate; if they differ, multiply by (file_SR / decSampleRate)
  let decFillRows = $derived(
    decModeInfo && decFileDuration != null
      ? Math.min(decModeInfo.height, Math.floor(decModeInfo.height * decFileDuration / decModeInfo.duration_s))
      : null
  );
  let decFillPct = $derived(
    decFillRows != null ? (decFillRows / decModeInfo.height * 100).toFixed(1) : null
  );

  // Suggest video decode when audio is clearly multi-frame
  let decFrameCount = $derived(
    decModeInfo && decFileDuration != null
      ? Math.floor(decFileDuration / decModeInfo.duration_s)
      : null
  );
  let decSuggestVideo = $derived(decFrameCount != null && decFrameCount >= 2);

  // Rows filled in the last frame (remainder after full frames)
  let decLastFrameFillRows = $derived(
    decModeInfo && decFileDuration != null
      ? (() => {
          const rem = decFileDuration % decModeInfo.duration_s;
          return rem < 1e-3
            ? decModeInfo.height
            : Math.floor(decModeInfo.height * (rem / decModeInfo.duration_s));
        })()
      : null
  );

  async function startDecode() {
    if (!decFile) return;
    decJob = { status: "running", progress: 0, message: "Uploading..." };
    decResultUrl = null;
    decResultIsVideo = false;
    try {
      const m = decAutoMode ? "auto" : decMode;
      const asVideo = decAsVideo && !decAutoMode;
      decJobId = await submitJob(
        "decode", decFile, m, { sampleRate: decSampleRate, asVideo, fps: decFps },
        (pct) => { decJob = { status: "running", progress: pct * 5, message: `Uploading... ${(pct * 100).toFixed(0)}%` }; }
      );
      watchJob(decJobId, (update) => {
        decJob = update;
        if (update.status === "done") {
          decResultUrl = resultUrl(decJobId);
          decResultIsVideo = asVideo;
        }
      });
    } catch (e) {
      decJob = { status: "error", progress: 0, message: e.message };
    }
  }

  function resetDecode() {
    if (decJobId) deleteJob(decJobId);
    decFile = null; decJob = null; decResultUrl = null; decJobId = null;
    decResultIsVideo = false;
  }

  // ── helpers ──────────────────────────────────────────────────────────────────
  function fmtN(n) {
    return n.toLocaleString("en-US");
  }
  function fmtDur(s) {
    if (s == null) return "?";
    return s < 60 ? `${s.toFixed(1)} s` : `${Math.floor(s/60)}m ${(s%60).toFixed(0)}s`;
  }
</script>

<!-- ── Layout ─────────────────────────────────────────────────────────────── -->
<div class="min-h-screen flex flex-col">

  <!-- Header -->
  <header class="border-b border-border px-6 py-3 flex items-center gap-4">
    <span class="text-accent font-bold tracking-widest text-lg">ANY2SOUND</span>
    <span class="text-dim text-xs">SSTV / HD Spectrogram Converter</span>
  </header>

  <!-- Tab bar -->
  <nav class="border-b border-border px-6 flex gap-0">
    {#each [["encode","Image / Video → Audio"],["decode","Audio → Image / Video"]] as [id, label]}
      <button
        class="px-5 py-3 text-sm border-b-2 transition-colors duration-100
               {activeTab === id
                 ? 'border-accent text-slate-100'
                 : 'border-transparent text-dim hover:text-slate-300'}"
        onclick={() => (activeTab = id)}
      >{label}</button>
    {/each}
  </nav>

  <!-- Main content -->
  <main class="flex-1 p-6 max-w-5xl mx-auto w-full">

    <!-- ── Encode tab ──────────────────────────────────────────────────────── -->
    {#if activeTab === "encode"}
      <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">

        <!-- Input -->
        <div class="card space-y-4">
          <h2 class="text-sm font-bold text-slate-300 uppercase tracking-wider">Input</h2>
          <ModeSelector {modes} bind:value={encMode} />
          <div>
            <label class="label" for="enc-sr">Sample Rate</label>
            <select id="enc-sr" class="select" bind:value={encSampleRate}>
              <option value={44100}>44 100 Hz</option>
              <option value={48000}>48 000 Hz</option>
              <option value={96000}>96 000 Hz</option>
              <option value={192000}>192 000 Hz</option>
            </select>
          </div>

          <!-- Dimensions preview -->
          {#if encModeInfo}
            <div class="rounded border border-border bg-zinc-900/60 px-3 py-2 text-xs text-dim space-y-1">
              <div class="text-slate-400 font-semibold uppercase tracking-wider text-[10px]">出力予測</div>
              <div class="flex flex-wrap gap-x-4 gap-y-0.5">
                <span>解像度 <span class="text-slate-300">{encModeInfo.width} × {encModeInfo.height}</span></span>
                <span>1フレーム <span class="text-slate-300">~{fmtDur(encModeInfo.duration_s)}</span></span>
                <span>サンプル数 <span class="text-slate-300">~{fmtN(Math.round(encModeInfo.duration_s * encSampleRate))}</span></span>
              </div>
              {#if encFileIsVideo && encVideoDuration != null}
                <div class="flex flex-wrap gap-x-4 gap-y-0.5 border-t border-border pt-1">
                  <span>動画長 <span class="text-slate-300">{fmtDur(encVideoDuration)}</span></span>
                  <span class="text-zinc-500">→ 各フレームが1枚の音声に変換されて連結</span>
                </div>
              {:else if encFileIsVideo}
                <div class="border-t border-border pt-1 text-zinc-500">動画読み込み中...</div>
              {/if}
            </div>
          {/if}

          <FileUpload
            bind:file={encFile}
            accept="image/*,video/*"
            label="Drop image or video here"
          />
          <div class="flex gap-2">
            <button
              class="btn-primary flex-1"
              disabled={!encFile || encJob?.status === "running"}
              onclick={startEncode}
            >
              {encJob?.status === "running" ? "Encoding..." : "Encode"}
            </button>
            {#if encJob?.status === "running"}
              <button class="btn-secondary text-red-400 border-red-900 hover:border-red-600"
                      onclick={() => cancelJob(encJobId)}>Stop</button>
            {:else if encJob}
              <button class="btn-secondary" onclick={resetEncode}>Reset</button>
            {/if}
          </div>
          <ProgressBar
            progress={encJob?.progress ?? 0}
            message={encJob?.message ?? ""}
            status={encJob?.status ?? "idle"}
          />
        </div>

        <!-- Output -->
        <div class="card space-y-4">
          <h2 class="text-sm font-bold text-slate-300 uppercase tracking-wider">Output</h2>

          {#if encResultUrl}
            <WaveformPlayer src={encResultUrl} />
            <a href={encResultUrl} download class="btn-cyan block text-center">Download WAV</a>
          {:else}
            <div class="h-24 flex items-center justify-center text-dim text-sm border border-dashed border-border rounded">
              Audio output will appear here
            </div>
          {/if}

          {#if encJob?.status === "error"}
            <pre class="text-xs text-red-400 bg-red-950/30 rounded p-3 overflow-auto max-h-32"
            >{encJob.error}</pre>
          {/if}
        </div>
      </div>
    {/if}

    <!-- ── Decode tab ──────────────────────────────────────────────────────── -->
    {#if activeTab === "decode"}
      <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">

        <!-- Input -->
        <div class="card space-y-4">
          <h2 class="text-sm font-bold text-slate-300 uppercase tracking-wider">Input</h2>
          <FileUpload
            bind:file={decFile}
            accept="audio/*"
            label="Drop audio file here"
          />

          <div>
            <label class="label" for="dec-sr">Sample Rate <span class="text-dim font-normal">(ファイルの実際の SR を無視して解釈)</span></label>
            <select id="dec-sr" class="select" bind:value={decSampleRate}>
              <option value={44100}>44 100 Hz</option>
              <option value={48000}>48 000 Hz</option>
              <option value={96000}>96 000 Hz</option>
              <option value={192000}>192 000 Hz</option>
            </select>
          </div>

          <!-- Mode override + video options -->
          <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
            <label class="flex items-center gap-2 text-sm text-dim cursor-pointer">
              <input type="checkbox" bind:checked={decAutoMode} class="accent-accent" />
              Auto-detect VIS
            </label>
            <label class="flex items-center gap-2 text-sm text-dim cursor-pointer">
              <input type="checkbox" bind:checked={decAsVideo}
                     disabled={decAutoMode} class="accent-accent" />
              Decode as video
            </label>
            {#if decAsVideo && !decAutoMode}
              <div class="flex items-center gap-2 text-sm text-dim">
                <label for="dec-fps">FPS</label>
                <select id="dec-fps" class="select w-24" bind:value={decFps}>
                  <option value={24}>24</option>
                  <option value={30}>30</option>
                  <option value={60}>60</option>
                </select>
              </div>
            {/if}
          </div>
          {#if !decAutoMode}
            <ModeSelector {modes} bind:value={decMode} fileDuration={decFileDuration} />
          {/if}

          <!-- Dimensions / fill preview -->
          {#if decModeInfo || decFileDuration != null}
            <div class="rounded border border-border bg-zinc-900/60 px-3 py-2 text-xs text-dim space-y-1.5">
              <div class="text-slate-400 font-semibold uppercase tracking-wider text-[10px]">次元情報</div>

              {#if decModeInfo}
                <div class="flex flex-wrap gap-x-4 gap-y-0.5">
                  <span>解像度 <span class="text-slate-300">{decModeInfo.width} × {decModeInfo.height}</span></span>
                  <span>期待時間 <span class="text-slate-300">~{fmtDur(decModeInfo.duration_s)}</span></span>
                  <span>期待サンプル数 <span class="text-slate-300">~{fmtN(decExpectedSamples)}</span></span>
                </div>
              {/if}

              {#if decFileDuration != null}
                <div class="flex flex-wrap gap-x-4 gap-y-0.5 border-t border-border pt-1.5">
                  <span>ファイル <span class="text-slate-300">{fmtDur(decFileDuration)}</span></span>
                  {#if decFrameCount != null && decFrameCount >= 2}
                    <span>フレーム数 <span class="text-slate-300 font-semibold">{decFrameCount} フレーム</span></span>
                  {/if}
                  {#if decLastFrameFillRows != null}
                    <span>最終フレーム充填
                      <span class="{decLastFrameFillRows >= decModeInfo.height ? 'text-green-400' : 'text-amber-400'} font-semibold">
                        {decLastFrameFillRows} / {decModeInfo.height} 行
                      </span>
                    </span>
                  {:else if !decModeInfo}
                    <span class="text-zinc-500">モードを指定すると充填率を表示</span>
                  {/if}
                </div>
                {#if decSuggestVideo && !decAsVideo}
                  <div class="border-t border-border pt-1.5 flex items-center gap-2">
                    <span class="text-amber-400 text-[11px]">複数フレームを検出 — 「Decode as video」を有効にすると MP4 で出力できます</span>
                  </div>
                {/if}
                {#if decModeInfo && decSampleRate !== 48000}
                  <div class="text-zinc-500 text-[10px]">※ SR不一致時は × (encode_SR / {decSampleRate.toLocaleString()}) で補正</div>
                {/if}
              {/if}
            </div>
          {/if}

          <div class="flex gap-2">
            <button
              class="btn-primary flex-1"
              disabled={!decFile || decJob?.status === "running"}
              onclick={startDecode}
            >
              {decJob?.status === "running" ? "Decoding..." : "Decode"}
            </button>
            {#if decJob?.status === "running"}
              <button class="btn-secondary text-red-400 border-red-900 hover:border-red-600"
                      onclick={() => cancelJob(decJobId)}>Stop</button>
            {:else if decJob}
              <button class="btn-secondary" onclick={resetDecode}>Reset</button>
            {/if}
          </div>
          <ProgressBar
            progress={decJob?.progress ?? 0}
            message={decJob?.message ?? ""}
            status={decJob?.status ?? "idle"}
          />
        </div>

        <!-- Output -->
        <div class="card space-y-4">
          <h2 class="text-sm font-bold text-slate-300 uppercase tracking-wider">Output</h2>

          {#if decResultUrl}
            {#if decResultIsVideo}
              <video
                src={decResultUrl}
                controls
                class="w-full rounded border border-border max-h-80"
              ></video>
              <a href={decResultUrl} download class="btn-cyan block text-center">Download MP4</a>
            {:else}
              <img
                src={decResultUrl}
                alt="Decoded"
                class="w-full rounded border border-border object-contain max-h-80"
              />
              <a href={decResultUrl} download class="btn-cyan block text-center">Download PNG</a>
            {/if}
          {:else}
            <div class="h-48 flex items-center justify-center text-dim text-sm border border-dashed border-border rounded">
              {decAsVideo && !decAutoMode ? "Decoded video will appear here" : "Decoded image will appear here"}
            </div>
          {/if}

          {#if decJob?.status === "error"}
            <pre class="text-xs text-red-400 bg-red-950/30 rounded p-3 overflow-auto max-h-32"
            >{decJob.error}</pre>
          {/if}
        </div>
      </div>
    {/if}
  </main>
</div>
