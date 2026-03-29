<script>
  import { onMount, onDestroy } from "svelte";

  let { src = null } = $props();

  let container;
  let ws = null;
  let playing = $state(false);
  let ready   = $state(false);
  let currentTime = $state(0);
  let duration    = $state(0);
  let volume      = $state(0.4);

  onMount(async () => {
    const WaveSurfer = (await import("wavesurfer.js")).default;
    ws = WaveSurfer.create({
      container,
      waveColor:      "#7c3aed",
      progressColor:  "#06b6d4",
      cursorColor:    "#ffffff40",
      backgroundColor:"#12121e",
      height:         80,
      barWidth:       2,
      barGap:         1,
      barRadius:      2,
      normalize:      true,
    });

    ws.setVolume(volume);
    ws.on("ready",   ()  => { ready = true; duration = ws.getDuration(); });
    ws.on("play",    ()  => (playing = true));
    ws.on("pause",   ()  => (playing = false));
    ws.on("finish",  ()  => (playing = false));
    ws.on("timeupdate", (t) => (currentTime = t));

    if (src) ws.load(src);
  });

  onDestroy(() => ws?.destroy());

  $effect(() => {
    if (ws && src) {
      ready = false;
      playing = false;
      ws.load(src);
    }
  });

  function setVolume(v) {
    volume = v;
    ws?.setVolume(v);
  }

  function togglePlay() {
    ws?.playPause();
  }

  function fmt(s) {
    const m = Math.floor(s / 60);
    const sec = Math.floor(s % 60).toString().padStart(2, "0");
    return `${m}:${sec}`;
  }
</script>

<div class="space-y-2">
  <!-- Waveform canvas -->
  <div bind:this={container} class="rounded overflow-hidden"></div>

  <!-- Controls -->
  <div class="flex items-center gap-3 text-sm">
    <button
      class="btn-primary w-20 text-center"
      disabled={!ready}
      onclick={togglePlay}
    >
      {playing ? "Pause" : "Play"}
    </button>

    <span class="text-dim text-xs tabular-nums">
      {fmt(currentTime)} / {fmt(duration)}
    </span>

    <label class="flex items-center gap-1 ml-auto text-xs text-dim">
      <svg xmlns="http://www.w3.org/2000/svg" class="w-3 h-3" viewBox="0 0 20 20" fill="currentColor">
        <path fill-rule="evenodd" d="M9.383 3.076A1 1 0 0110 4v12a1 1 0 01-1.707.707L4.586 13H2a1 1 0 01-1-1V8a1 1 0 011-1h2.586l3.707-3.707a1 1 0 011.09-.217zM14.657 2.929a1 1 0 011.414 0A9.972 9.972 0 0119 10a9.972 9.972 0 01-2.929 7.071 1 1 0 01-1.414-1.414A7.971 7.971 0 0017 10c0-2.21-.894-4.208-2.343-5.657a1 1 0 010-1.414z" clip-rule="evenodd" />
      </svg>
      <input
        type="range" min="0" max="1" step="0.01"
        value={volume}
        oninput={(e) => setVolume(+e.currentTarget.value)}
        class="w-20 accent-violet-500 cursor-pointer"
      />
    </label>

    {#if !ready && src}
      <span class="text-dim text-xs animate-pulse">Loading...</span>
    {/if}
  </div>
</div>
