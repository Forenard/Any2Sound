<script>
  let { progress = 0, message = "", status = "idle" } = $props();

  const color = $derived(
    status === "error"     ? "bg-red-500"    :
    status === "done"      ? "bg-emerald-500":
    status === "cancelled" ? "bg-zinc-500"   : "bg-accent"
  );
</script>

{#if status !== "idle"}
  <div class="space-y-1">
    <div class="flex justify-between text-xs text-dim">
      <span class="truncate">{message}</span>
      <span class="ml-2 flex-shrink-0">{progress.toFixed(0)}%</span>
    </div>
    <div class="h-1.5 bg-bg rounded-full overflow-hidden">
      <div
        class="h-full rounded-full transition-all duration-300 {color}"
        style="width: {progress}%"
      ></div>
    </div>
  </div>
{/if}
