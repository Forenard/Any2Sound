<script>
  let { accept = "*", label = "Drop file here", file = $bindable(null) } = $props();

  let dragging = $state(false);
  let inputEl;

  function onDrop(e) {
    e.preventDefault();
    dragging = false;
    const f = e.dataTransfer?.files?.[0];
    if (f) file = f;
  }

  function onInput(e) {
    file = e.target.files?.[0] ?? null;
  }

  function clear() {
    file = null;
    if (inputEl) inputEl.value = "";
  }
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div
  role="button"
  tabindex="0"
  class="relative border-2 border-dashed rounded-lg p-6 text-center cursor-pointer
         transition-colors duration-150
         {dragging ? 'border-accent bg-accent/10' : 'border-border hover:border-accent/60'}"
  ondragover={(e) => { e.preventDefault(); dragging = true; }}
  ondragleave={() => (dragging = false)}
  ondrop={onDrop}
  onclick={() => inputEl?.click()}
  onkeydown={(e) => e.key === "Enter" && inputEl?.click()}
>
  <input
    bind:this={inputEl}
    type="file"
    {accept}
    class="hidden"
    oninput={onInput}
  />

  {#if file}
    <div class="flex items-center justify-between gap-2">
      <div class="text-left overflow-hidden">
        <p class="text-sm text-slate-200 truncate">{file.name}</p>
        <p class="text-xs text-dim">{(file.size / 1024).toFixed(1)} KB</p>
      </div>
      <button
        class="text-dim hover:text-red-400 text-lg leading-none flex-shrink-0"
        onclick={(e) => { e.stopPropagation(); clear(); }}
        aria-label="Remove file"
      >x</button>
    </div>
  {:else}
    <p class="text-dim text-sm">{label}</p>
    <p class="text-xs text-dim/60 mt-1">or click to browse</p>
  {/if}
</div>
