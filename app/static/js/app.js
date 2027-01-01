/**
 * ROSY DIARY interactive behaviors:
 * - Mobile sidebar drawer
 * - Flash message dismissal
 * - Polaroid lightbox preview
 * - CSRF-protected favorite toggle buttons
 * - Journal rich-text formatting toolbar
 */
(function () {
  // Mobile sidebar drawer
  const sidebar = document.getElementById("sidebar");
  const backdrop = document.getElementById("sidebarBackdrop");
  const openBtn = document.getElementById("menuToggle");
  const closeBtn = document.getElementById("menuClose");

  function toggleMenu(open) {
    if (!sidebar) return;
    sidebar.classList.toggle("open", open);
    if (backdrop) backdrop.classList.toggle("open", open);
    document.body.style.overflow = open ? "hidden" : "";
  }
  if (openBtn) openBtn.addEventListener("click", () => toggleMenu(true));
  if (closeBtn) closeBtn.addEventListener("click", () => toggleMenu(false));
  if (backdrop) backdrop.addEventListener("click", () => toggleMenu(false));
  document.querySelectorAll(".sidebar .nav-item").forEach((item) => {
    if (item.tagName === "A") {
      item.addEventListener("click", () => toggleMenu(false));
    }
  });

  // Flash message close buttons
  document.querySelectorAll(".flash-close").forEach((btn) => {
    btn.addEventListener("click", () => btn.closest(".flash-item")?.remove());
  });

  // Lightbox preview
  const lightbox = document.getElementById("lightbox");
  const lightboxImg = document.getElementById("lightboxImg");
  const lightboxCaption = document.getElementById("lightboxCaption");
  const lightboxClose = document.getElementById("lightboxClose");

  function closeLightbox() {
    if (!lightbox) return;
    lightbox.classList.remove("open");
    lightbox.setAttribute("aria-hidden", "true");
    if (lightboxImg) lightboxImg.src = "";
  }

  document.querySelectorAll("[data-lightbox-src]").forEach((el) => {
    el.addEventListener("click", (e) => {
      e.preventDefault();
      if (!lightbox || !lightboxImg) return;
      lightboxImg.src = el.getAttribute("data-lightbox-src");
      lightboxImg.alt = el.getAttribute("data-lightbox-caption") || "Memory preview";
      if (lightboxCaption) {
        lightboxCaption.textContent = el.getAttribute("data-lightbox-caption") || "";
      }
      lightbox.classList.add("open");
      lightbox.setAttribute("aria-hidden", "false");
    });
  });

  if (lightboxClose) lightboxClose.addEventListener("click", closeLightbox);
  if (lightbox) {
    lightbox.addEventListener("click", (e) => {
      if (e.target === lightbox) closeLightbox();
    });
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeLightbox();
  });

  // AJAX Favorite toggle with CSRF token
  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";
  document.querySelectorAll("[data-favorite-url]").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.preventDefault();
      e.stopPropagation();
      const url = btn.getAttribute("data-favorite-url");
      try {
        const res = await fetch(url, {
          method: "POST",
          headers: { "X-CSRFToken": csrfToken, "Accept": "application/json" },
        });
        if (!res.ok) return;
        const data = await res.json();
        btn.classList.toggle("is-fav", Boolean(data.is_favorite));
        const icon = btn.querySelector("i");
        if (icon) {
          icon.className = data.is_favorite ? "bi bi-heart-fill" : "bi bi-heart";
        }
      } catch (_err) {
        // Ignore transient network errors
      }
    });
  });

  // Rich text toolbar helper for journal textarea
  document.querySelectorAll("[data-md-wrap], [data-md-prefix]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.closest("[data-editor-for]")?.getAttribute("data-editor-for");
      const textarea = targetId ? document.getElementById(targetId) : null;
      if (!textarea) return;

      const start = textarea.selectionStart;
      const end = textarea.selectionEnd;
      const selected = textarea.value.slice(start, end);
      const wrap = btn.getAttribute("data-md-wrap");
      const prefix = btn.getAttribute("data-md-prefix");

      if (wrap) {
        const replacement = `${wrap}${selected || "text"}${wrap}`;
        textarea.setRangeText(replacement, start, end, "end");
      } else if (prefix) {
        const lineStart = textarea.value.lastIndexOf("\n", start - 1) + 1;
        textarea.setRangeText(`${prefix}${textarea.value.slice(lineStart, end)}`, lineStart, end, "end");
      }
      textarea.focus();
    });
  });

  // Live AI photo analysis preview + client-side image compression on upload form
  const photoInput = document.getElementById("photos");
  const compressStatus = document.getElementById("compressStatus");
  const analyzeBtn = document.getElementById("aiAnalyzeBtn");
  const autoCheck = document.getElementById("autoCategorize");
  const aiPreview = document.getElementById("aiPreview");
  const aiThumb = document.getElementById("aiPreviewThumb");
  const aiCat = document.getElementById("aiPreviewCategory");
  const aiMod = document.getElementById("aiPreviewModule");
  const aiConf = document.getElementById("aiPreviewConfidence");
  const aiReason = document.getElementById("aiPreviewReason");

  function formatBytes(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  function compressImageFile(file, maxSide = 1920, quality = 0.85) {
    return new Promise((resolve) => {
      if (!file || !file.type.startsWith("image/") || file.type === "image/gif") {
        resolve(file);
        return;
      }
      const img = new Image();
      const objUrl = URL.createObjectURL(file);
      img.onload = () => {
        URL.revokeObjectURL(objUrl);
        let { width, height } = img;
        const needsResize = Math.max(width, height) > maxSide;
        if (!needsResize && file.size < 450 * 1024) {
          resolve(file);
          return;
        }
        if (needsResize) {
          const scale = maxSide / Math.max(width, height);
          width = Math.round(width * scale);
          height = Math.round(height * scale);
        }
        const canvas = document.createElement("canvas");
        canvas.width = width;
        canvas.height = height;
        const ctx = canvas.getContext("2d");
        if (!ctx) {
          resolve(file);
          return;
        }
        ctx.fillStyle = "#FFFFFF";
        ctx.fillRect(0, 0, width, height);
        ctx.drawImage(img, 0, 0, width, height);
        canvas.toBlob(
          (blob) => {
            if (!blob || blob.size >= file.size) {
              resolve(file);
              return;
            }
            const baseName = file.name.replace(/\.[^.]+$/, "") || "photo";
            resolve(new File([blob], `${baseName}.jpg`, { type: "image/jpeg", lastModified: Date.now() }));
          },
          "image/jpeg",
          quality
        );
      };
      img.onerror = () => {
        URL.revokeObjectURL(objUrl);
        resolve(file);
      };
      img.src = objUrl;
    });
  }

  async function compressSelectedPhotos() {
    if (!photoInput || !photoInput.files || !photoInput.files.length) return;
    if (!photoInput.hasAttribute("data-compress-images") || typeof DataTransfer === "undefined") return;

    const originals = Array.from(photoInput.files);
    const beforeTotal = originals.reduce((sum, f) => sum + f.size, 0);
    if (compressStatus) compressStatus.textContent = "Optimizing photo(s) for faster upload...";

    const processed = await Promise.all(originals.map((f) => compressImageFile(f)));
    const afterTotal = processed.reduce((sum, f) => sum + f.size, 0);

    try {
      const dt = new DataTransfer();
      processed.forEach((f) => dt.items.add(f));
      photoInput.files = dt.files;
    } catch (_err) {
      // Browser prevented programmatic FileList replacement; keep originals
    }

    if (compressStatus) {
      if (afterTotal < beforeTotal) {
        const pct = Math.round(((beforeTotal - afterTotal) / beforeTotal) * 100);
        compressStatus.textContent = `Optimized ${processed.length} photo(s): ${formatBytes(beforeTotal)} -> ${formatBytes(afterTotal)} (${pct}% smaller, ready for fast upload).`;
      } else {
        compressStatus.textContent = `${processed.length} photo(s) ready (${formatBytes(beforeTotal)}).`;
      }
    }
  }

  let activeObjectUrl = null;

  function showThumb(file) {
    if (!aiThumb || !file || !file.type.startsWith("image/")) return;
    if (activeObjectUrl) URL.revokeObjectURL(activeObjectUrl);
    activeObjectUrl = URL.createObjectURL(file);
    aiThumb.src = activeObjectUrl;
    aiThumb.hidden = false;
  }

  async function runAiPreview(manualTrigger = false) {
    if (!photoInput || !aiPreview) return;
    if (!photoInput.files || !photoInput.files.length) {
      if (manualTrigger) {
        aiPreview.hidden = false;
        if (aiThumb) aiThumb.hidden = true;
        if (aiCat) aiCat.textContent = "No photo selected";
        if (aiMod) aiMod.textContent = "";
        if (aiConf) aiConf.textContent = "";
        if (aiReason) aiReason.textContent = "Please choose a photo first, then click Analyze Photo.";
      }
      return;
    }

    const url = photoInput.getAttribute("data-ai-analyze-url");
    if (!url) return;

    const selectedFile = photoInput.files[0];
    showThumb(selectedFile);

    // Reset cached AI result whenever a new photo is analyzed
    const cachedCat = document.getElementById("aiCachedCategory");
    const cachedMod = document.getElementById("aiCachedModule");
    const cachedSrc = document.getElementById("aiCachedSource");
    if (cachedCat) cachedCat.value = "";
    if (cachedMod) cachedMod.value = "";
    if (cachedSrc) cachedSrc.value = "";

    aiPreview.hidden = false;
    if (aiCat) aiCat.textContent = "Analyzing photo...";
    if (aiMod) aiMod.textContent = "";
    if (aiConf) aiConf.textContent = "";
    if (aiReason) aiReason.textContent = "Checking scene details and choosing the best category...";
    if (analyzeBtn) analyzeBtn.disabled = true;

    const formData = new FormData();
    formData.append("photo", selectedFile);
    if (csrfToken) formData.append("csrf_token", csrfToken);
    const titleInput = document.getElementById("title");
    if (titleInput && titleInput.value.trim()) {
      formData.append("title", titleInput.value.trim());
    }

    try {
      const res = await fetch(url, {
        method: "POST",
        headers: { "X-CSRFToken": csrfToken, "Accept": "application/json" },
        body: formData,
        credentials: "same-origin",
      });

      const contentType = res.headers.get("content-type") || "";
      if (!contentType.includes("application/json")) {
        if (aiCat) aiCat.textContent = `Error (${res.status})`;
        if (aiReason) aiReason.textContent = "Session expired or CSRF check failed. Please refresh the page (Ctrl + F5) and try again.";
        return;
      }

      const data = await res.json();
      if (!res.ok) {
        if (aiCat) aiCat.textContent = data.error || "Could not analyze photo";
        if (aiReason) aiReason.textContent = "";
        return;
      }

      if (aiCat) aiCat.textContent = data.category;
      if (aiMod) {
        aiMod.textContent =
          data.target_module === "achievement"
            ? "Saves to: Achievements"
            : `Saves to: Photo Album (${data.category})`;
      }
      if (aiConf) {
        aiConf.textContent = `${data.source_label} · ${Math.round((data.confidence || 0) * 100)}% match`;
      }
      if (aiReason) aiReason.textContent = data.reason || "";

      // Cache result so clicking Save does NOT call Gemini a second time
      if (cachedCat && data.category) cachedCat.value = data.category;
      if (cachedMod && data.target_module) cachedMod.value = data.target_module;
      if (cachedSrc && data.source) cachedSrc.value = data.source;

      // Pre-fill empty fields so user edits are always preserved
      const captionInput = document.getElementById("caption");
      const tagsInput = document.getElementById("tags");
      const descInput = document.getElementById("description");
      if (titleInput && !titleInput.value.trim() && data.title) titleInput.value = data.title;
      if (captionInput && !captionInput.value.trim() && data.caption) captionInput.value = data.caption;
      if (tagsInput && !tagsInput.value.trim() && data.tags) tagsInput.value = data.tags;
      if (descInput && !descInput.value.trim() && data.description) descInput.value = data.description;
    } catch (_err) {
      if (aiCat) aiCat.textContent = "Preview failed";
      if (aiReason) aiReason.textContent = "AI will still analyze and sort your photo when you click Save to Scrapbook.";
    } finally {
      if (analyzeBtn) analyzeBtn.disabled = false;
    }
  }

  if (photoInput) {
    photoInput.addEventListener("change", async () => {
      if (photoInput.hasAttribute("data-compress-images")) {
        await compressSelectedPhotos();
      }
      if (photoInput.hasAttribute("data-ai-analyze-url") && (!autoCheck || autoCheck.checked)) {
        runAiPreview(false);
      }
    });
  }
  if (analyzeBtn) {
    analyzeBtn.addEventListener("click", () => runAiPreview(true));
  }

  // AI Daily Journal Writer (casual text or voice -> proper diary entry)
  const aiJournalCard = document.querySelector("[data-ai-journal-url]");
  const aiJournalNotes = document.getElementById("aiJournalNotes");
  const aiJournalLang = document.getElementById("aiJournalLang");
  const aiWriteBtn = document.getElementById("aiWriteBtn");
  const aiVoiceBtn = document.getElementById("aiVoiceBtn");
  const aiJournalStatus = document.getElementById("aiJournalStatus");

  if (aiJournalCard && aiWriteBtn && aiJournalNotes) {
    const aiUrl = aiJournalCard.getAttribute("data-ai-journal-url");

    aiWriteBtn.addEventListener("click", async () => {
      const notes = aiJournalNotes.value.trim();
      if (!notes) {
        if (aiJournalStatus) aiJournalStatus.textContent = "Please tell me a little about your day first.";
        aiJournalNotes.focus();
        return;
      }

      aiWriteBtn.disabled = true;
      if (aiJournalStatus) aiJournalStatus.textContent = "Writing your diary entry properly...";

      const formData = new FormData();
      formData.append("notes", notes);
      formData.append("language", aiJournalLang ? aiJournalLang.value : "english");
      const dateInput = document.getElementById("entry_date");
      if (dateInput && dateInput.value) formData.append("entry_date", dateInput.value);
      if (csrfToken) formData.append("csrf_token", csrfToken);

      try {
        const res = await fetch(aiUrl, {
          method: "POST",
          headers: { "X-CSRFToken": csrfToken, "Accept": "application/json" },
          body: formData,
          credentials: "same-origin",
        });

        const contentType = res.headers.get("content-type") || "";
        if (!contentType.includes("application/json")) {
          if (aiJournalStatus) aiJournalStatus.textContent = `Error (${res.status}). Refresh the page (Ctrl + F5) and try again.`;
          return;
        }

        const data = await res.json();
        if (!res.ok) {
          if (aiJournalStatus) aiJournalStatus.textContent = data.error || "Could not generate diary entry.";
          return;
        }

        const titleInput = document.getElementById("title");
        const contentInput = document.getElementById("journalContent");
        const tagsInput = document.getElementById("tags");

        if (titleInput && data.title) titleInput.value = data.title;
        if (contentInput && data.content) contentInput.value = data.content;
        if (tagsInput && data.tags) tagsInput.value = data.tags;
        if (data.mood) {
          const moodRadio = document.querySelector(`input[name="mood"][value="${data.mood}"]`);
          if (moodRadio) moodRadio.checked = true;
        }

        if (aiJournalStatus) {
          aiJournalStatus.textContent = `Done with ${data.source_label}! Review below and click Save Entry.`;
        }
        if (contentInput) contentInput.scrollIntoView({ behavior: "smooth", block: "center" });
      } catch (_err) {
        if (aiJournalStatus) aiJournalStatus.textContent = "Could not connect to AI writer. Please try again.";
      } finally {
        aiWriteBtn.disabled = false;
      }
    });

    // Optional browser voice input (Web Speech API)
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (aiVoiceBtn) {
      if (!SpeechRecognition) {
        aiVoiceBtn.style.display = "none";
      } else {
        let recognition = null;
        let listening = false;
        aiVoiceBtn.addEventListener("click", () => {
          if (listening && recognition) {
            recognition.stop();
            return;
          }
          recognition = new SpeechRecognition();
          recognition.lang = aiJournalLang && aiJournalLang.value === "tamil" ? "ta-IN" : "en-IN";
          recognition.interimResults = false;
          recognition.continuous = true;
          listening = true;
          aiVoiceBtn.innerHTML = '<i class="bi bi-stop-circle-fill"></i> Stop';
          if (aiJournalStatus) aiJournalStatus.textContent = "Listening... speak naturally about your day.";

          recognition.onresult = (event) => {
            let chunk = "";
            for (let i = event.resultIndex; i < event.results.length; i++) {
              chunk += event.results[i][0].transcript + " ";
            }
            aiJournalNotes.value = (aiJournalNotes.value + " " + chunk).trim();
          };
          recognition.onerror = () => {
            if (aiJournalStatus) aiJournalStatus.textContent = "Voice input stopped or microphone permission denied.";
          };
          recognition.onend = () => {
            listening = false;
            aiVoiceBtn.innerHTML = '<i class="bi bi-mic-fill"></i> Speak';
            if (aiJournalStatus && aiJournalNotes.value.trim()) {
              aiJournalStatus.textContent = "Got your voice notes! Click 'Write Properly with AI'.";
            }
          };
          recognition.start();
        });
      }
    }
  }
})();
