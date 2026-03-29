/** Thin wrapper around the Any2Sound REST API. */

const BASE = "/api";

/**
 * Fetch all available modes from the backend.
 * @returns {Promise<{name,group,width,height,duration_s}[]>}
 */
export async function fetchModes() {
  const res = await fetch(`${BASE}/modes`);
  const data = await res.json();
  return data.modes;
}

/**
 * Submit an encode or decode job.
 *
 * @param {"encode"|"decode"} action
 * @param {File}   file
 * @param {string} mode
 * @param {object} opts            - { sampleRate, asVideo, fps }
 * @param {function} onUploadProgress - called with 0..1 during upload
 * @returns {Promise<string>} job_id
 */
export function submitJob(action, file, mode, opts = {}, onUploadProgress = null) {
  const form = new FormData();
  form.append("action", action);
  form.append("file", file);
  form.append("mode", mode);
  form.append("sample_rate", String(opts.sampleRate ?? 48000));
  form.append("as_video", String(opts.asVideo ?? false));
  form.append("fps", String(opts.fps ?? 30));

  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    if (onUploadProgress) {
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) onUploadProgress(e.loaded / e.total);
      };
    }
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(JSON.parse(xhr.responseText).job_id);
      } else {
        const msg = (() => { try { return JSON.parse(xhr.responseText).detail; } catch { return null; } })();
        reject(new Error(msg ?? `HTTP ${xhr.status}`));
      }
    };
    xhr.onerror = () => reject(new Error("Network error"));
    xhr.open("POST", `${BASE}/jobs`);
    xhr.send(form);
  });
}

/**
 * Subscribe to Server-Sent Events for a job.
 *
 * @param {string}   jobId
 * @param {function} onUpdate  called with each progress object
 * @returns {EventSource}  call .close() to stop
 */
export function watchJob(jobId, onUpdate) {
  const es = new EventSource(`${BASE}/jobs/${jobId}`);
  es.onmessage = (e) => {
    const data = JSON.parse(e.data);
    onUpdate(data);
    if (data.done) es.close();
  };
  es.onerror = () => {
    onUpdate({ status: "error", message: "Connection lost", done: true });
    es.close();
  };
  return es;
}

/**
 * Return the URL for downloading a job result.
 * @param {string} jobId
 */
export function resultUrl(jobId) {
  return `${BASE}/jobs/${jobId}/result`;
}

/**
 * Cancel a running job.
 * @param {string} jobId
 */
export async function cancelJob(jobId) {
  await fetch(`${BASE}/jobs/${jobId}/cancel`, { method: "POST" });
}

/**
 * Delete a job and its temp files.
 * @param {string} jobId
 */
export async function deleteJob(jobId) {
  await fetch(`${BASE}/jobs/${jobId}`, { method: "DELETE" });
}
