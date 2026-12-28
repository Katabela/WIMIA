document.addEventListener("DOMContentLoaded", () => {
  // Keep the initials visible when an image cannot be retrieved.
  document.querySelectorAll(".avatar-image").forEach(img => {
    const fallback = () => { img.hidden = true; };
    img.addEventListener("error", fallback, {once: true});
    if (img.complete && !img.naturalWidth) fallback();
  });

  const photoInput = document.getElementById("profile_photo");
  const preview = document.querySelector(".avatar-new-preview");
  const removeInput = document.getElementById("remove_photo");
  let previewUrl;
  function resetPreview() {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = undefined;
    if (preview) { preview.hidden = true; preview.removeAttribute("src"); }
  }
  photoInput?.addEventListener("change", () => {
    resetPreview();
    const selected = photoInput.files?.[0];
    if (selected && removeInput) removeInput.checked = false;
    if (!selected || selected.size > 5 * 1024 * 1024 || !preview) return;
    if (!["image/jpeg", "image/png", "image/webp"].includes(selected.type)) return;
    previewUrl = URL.createObjectURL(selected);
    preview.src = previewUrl;
    preview.hidden = false;
  });
  preview?.addEventListener("error", resetPreview);
  removeInput?.addEventListener("change", () => {
    if (removeInput.checked && photoInput) {
      photoInput.value = "";
      resetPreview();
    }
  });

  const notes = document.querySelector("[data-notes-schedule]");
  if (!notes) return;
  const text = notes.querySelector(".notes-schedule-text");
  const details = notes.querySelector("details");
  const feedback = notes.querySelector(".notes-feedback");
  const share = document.querySelector("[data-share-schedule]");
  const copy = document.querySelector("[data-copy-schedule]");
  const showText = message => {
    details.open = true;
    text.focus();
    text.select();
    feedback.textContent = message;
  };
  if (copy) {
    copy.hidden = false;
    copy.addEventListener("click", async () => {
      try {
        if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
        await navigator.clipboard.writeText(text.value.trim());
        feedback.textContent = "Schedule copied — open Notes and paste it into a new note.";
      } catch {
        showText("Copy the selected schedule text, then paste it into Notes.");
      }
    });
  }
  const shareData = { text: text.value.trim() };
  if (share && typeof navigator.share === "function" &&
      (!navigator.canShare || navigator.canShare(shareData))) {
    share.hidden = false;
    share.addEventListener("click", async () => {
      try {
        await navigator.share(shareData);
      } catch (err) {
        if (err.name !== "AbortError") showText("Sharing isn't available. Copy the schedule text instead.");
      }
    });
  }
});
