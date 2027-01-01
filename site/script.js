(function () {
  // Mobile Navigation Toggle
  const navToggle = document.getElementById("nav-toggle");
  const mobileMenu = document.getElementById("mobile-menu");
  if (navToggle && mobileMenu) {
    navToggle.addEventListener("click", () => {
      const isOpen = mobileMenu.classList.toggle("open");
      navToggle.setAttribute("aria-expanded", String(isOpen));
    });
    mobileMenu.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => {
        mobileMenu.classList.remove("open");
        navToggle.setAttribute("aria-expanded", "false");
      });
    });
  }

  // Reusable Tab Switcher
  function setupTabs(buttonSelector, panelSelector, dataAttr) {
    const buttons = document.querySelectorAll(buttonSelector);
    const panels = document.querySelectorAll(panelSelector);
    buttons.forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.getAttribute(dataAttr);
        buttons.forEach((b) => {
          const active = b === btn;
          b.classList.toggle("active", active);
          b.setAttribute("aria-selected", String(active));
        });
        panels.forEach((p) => {
          p.classList.toggle("active", p.id === target);
        });
      });
    });
  }

  setupTabs("[data-cap-tab]", ".cap-panel", "data-cap-tab");
  setupTabs("[data-os-tab]", ".install-panel", "data-os-tab");
  setupTabs("[data-pro-os-tab]", ".pro-install-panel", "data-pro-os-tab");

  // Interactive YouTube Tutorial Playlist Switcher
  const tutorialPlayer = document.getElementById("tutorial-player");
  const tutorialNowPlaying = document.getElementById("tutorial-now-playing");
  const episodeButtons = document.querySelectorAll("[data-video-id]");
  if (tutorialPlayer && episodeButtons.length) {
    episodeButtons.forEach((btn) => {
      btn.addEventListener("click", () => {
        const videoId = btn.getAttribute("data-video-id");
        if (!videoId) return;
        tutorialPlayer.src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(
          videoId
        )}?list=PLElp3jjt_wdc&autoplay=1`;
        episodeButtons.forEach((b) => {
          const active = b === btn;
          b.classList.toggle("active", active);
          b.setAttribute("aria-pressed", String(active));
        });
        if (tutorialNowPlaying) {
          const label = btn.getAttribute("data-video-title") || "";
          if (label) tutorialNowPlaying.textContent = label;
        }
      });
    });
  }

  // Toast helper
  const toastEl = document.getElementById("toast");
  let toastTimer = null;
  function showToast(msg) {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.classList.add("show");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      toastEl.classList.remove("show");
    }, 2200);
  }

  // Copy-to-Clipboard with fallback
  document.querySelectorAll("[data-copy-target]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-copy-target");
      const codeEl = document.getElementById(targetId);
      if (!codeEl) return;
      const text = codeEl.textContent.trim();
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard
          .writeText(text)
          .then(() => showToast("Copied command to clipboard"))
          .catch(() => fallbackCopy(text));
      } else {
        fallbackCopy(text);
      }
    });
  });

  function fallbackCopy(text) {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try {
      document.execCommand("copy");
      showToast("Copied command to clipboard");
    } catch (_) {
      showToast("Select and copy the command manually");
    }
    document.body.removeChild(ta);
  }

  // Lightbox Modal for Feature & Screenshot Cards
  const lightbox = document.getElementById("lightbox");
  const lightboxImg = document.getElementById("lightbox-img");
  const lightboxCaption = document.getElementById("lightbox-caption");
  const lightboxPrev = document.getElementById("lightbox-prev");
  const lightboxNext = document.getElementById("lightbox-next");
  const lightboxCounter = document.getElementById("lightbox-counter");
  const lightboxClose = document.getElementById("lightbox-close");

  let lightboxGroupItems = [];
  let lightboxGroupIndex = -1;

  function renderLightboxItem(src, caption) {
    if (!lightbox || !lightboxImg || !lightboxCaption) return;
    lightboxImg.src = src;
    lightboxImg.alt = caption;
    lightboxCaption.textContent = caption;

    const hasGallery = lightboxGroupItems.length > 1 && lightboxGroupIndex >= 0;
    if (lightboxPrev) lightboxPrev.hidden = !hasGallery;
    if (lightboxNext) lightboxNext.hidden = !hasGallery;
    if (lightboxCounter) {
      lightboxCounter.hidden = !hasGallery;
      lightboxCounter.textContent = hasGallery
        ? `${lightboxGroupIndex + 1} / ${lightboxGroupItems.length}`
        : "";
    }
    lightbox.classList.add("open");
  }

  function openLightboxFromCard(card) {
    const groupName = card.getAttribute("data-lightbox-group");
    if (groupName) {
      const escapedGroup =
        window.CSS && typeof window.CSS.escape === "function"
          ? window.CSS.escape(groupName)
          : groupName.replace(/"/g, '\\"');
      lightboxGroupItems = Array.from(
        document.querySelectorAll(`[data-lightbox-group="${escapedGroup}"]`)
      );
      lightboxGroupIndex = lightboxGroupItems.indexOf(card);
    } else {
      lightboxGroupItems = [];
      lightboxGroupIndex = -1;
    }
    const img = card.querySelector("img");
    const src = img ? img.src : card.getAttribute("data-lightbox-src");
    const caption = card.getAttribute("data-lightbox-caption") || "";
    renderLightboxItem(src, caption);
  }

  function stepLightbox(delta) {
    if (lightboxGroupItems.length < 2) return;
    lightboxGroupIndex =
      (lightboxGroupIndex + delta + lightboxGroupItems.length) % lightboxGroupItems.length;
    const card = lightboxGroupItems[lightboxGroupIndex];
    const img = card.querySelector("img");
    const src = img ? img.src : card.getAttribute("data-lightbox-src");
    const caption = card.getAttribute("data-lightbox-caption") || "";
    renderLightboxItem(src, caption);
  }

  function closeLightbox() {
    if (!lightbox) return;
    lightbox.classList.remove("open");
    lightboxGroupItems = [];
    lightboxGroupIndex = -1;
  }

  document.querySelectorAll("[data-lightbox-src]").forEach((card) => {
    card.addEventListener("click", () => openLightboxFromCard(card));
    card.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openLightboxFromCard(card);
      }
    });
  });

  if (lightboxPrev) {
    lightboxPrev.addEventListener("click", () => stepLightbox(-1));
  }
  if (lightboxNext) {
    lightboxNext.addEventListener("click", () => stepLightbox(1));
  }
  if (lightboxClose) {
    lightboxClose.addEventListener("click", closeLightbox);
  }
  if (lightbox) {
    lightbox.addEventListener("click", (e) => {
      if (e.target === lightbox) closeLightbox();
    });
  }

  // EstiSketch Pro Merchant of Record Checkout & Post-Checkout Modal
  const ESTISKETCH_PRO_CHECKOUT = {
    provider: "polar",
    checkoutUrl: "https://buy.polar.sh/polar_cl_vbEHaK0oLmD6wX477gnQyITgw0X777Sz1K1FB339FGu",
    supportEmail: "support@estisketch.com",
  };

  const proModal = document.getElementById("pro-checkout-modal");
  const proModalClose = document.getElementById("pro-modal-close");
  const proModalTitle = document.getElementById("pro-modal-title");
  const proModalIntro = document.getElementById("pro-modal-intro");

  function openProModal(mode) {
    if (!proModal) return;
    if (proModalTitle && proModalIntro) {
      if (mode === "confirmed") {
        proModalTitle.textContent = "Purchase Confirmed — Activate EstiSketch Pro";
        proModalIntro.innerHTML =
          "Your offline <code>ESPRO1.&lt;payload&gt;.&lt;signature&gt;</code> license key is ready on your checkout receipt and has been sent to your email. Follow the steps below to activate EstiSketch Pro offline:";
      } else {
        proModalTitle.textContent = "Your Offline Ed25519 License Key & Activation Guide";
        proModalIntro.innerHTML =
          "Your signed <code>ESPRO1.&lt;payload&gt;.&lt;signature&gt;</code> license key is included on your checkout receipt and sent straight to your email address. No account login or internet connection is required inside EstiSketch.";
      }
    }
    proModal.classList.add("open");
  }

  function closeProModal() {
    if (!proModal) return;
    proModal.classList.remove("open");
  }

  if (proModalClose) {
    proModalClose.addEventListener("click", closeProModal);
  }
  if (proModal) {
    proModal.addEventListener("click", (e) => {
      if (e.target === proModal) closeProModal();
    });
  }

  document.querySelectorAll("[data-open-activation]").forEach((btn) => {
    btn.addEventListener("click", () => openProModal("guide"));
  });

  document.querySelectorAll("[data-close-pro-modal]").forEach((el) => {
    el.addEventListener("click", () => closeProModal());
  });

  document.querySelectorAll("[data-pro-checkout]").forEach((link) => {
    const liveUrl = ESTISKETCH_PRO_CHECKOUT.checkoutUrl;
    link.setAttribute("href", liveUrl);
    link.addEventListener("click", async (e) => {
      if (!liveUrl) {
        e.preventDefault();
        openProModal("guide");
        return;
      }
      const polar = window.PolarEmbedCheckout;
      if (polar && typeof polar.create === "function") {
        e.preventDefault();
        try {
          const checkout = await polar.create(liveUrl, "dark");
          if (checkout && typeof checkout.addEventListener === "function") {
            checkout.addEventListener("success", () => openProModal("confirmed"));
            checkout.addEventListener("confirmed", () => openProModal("confirmed"));
          }
        } catch (_) {
          window.location.href = liveUrl;
        }
      }
      // If Polar embed script is blocked, allow default navigation to hosted checkoutUrl
    });
  });

  try {
    const params = new URLSearchParams(window.location.search);
    if (params.get("checkout") === "success") {
      openProModal("confirmed");
    }
  } catch (_) {
    // ignore invalid query strings
  }

  // Dynamic Latest GitHub Release Download Links
  function syncLatestReleaseDownloads() {
    const releaseButtons = document.querySelectorAll("[data-release-asset]");
    if (!releaseButtons.length) return;

    const GITHUB_REPO = "andyswings/EstiSketch";
    const RELEASES_API_LATEST = `https://api.github.com/repos/${GITHUB_REPO}/releases/latest`;
    const RELEASES_API_LIST = `https://api.github.com/repos/${GITHUB_REPO}/releases?per_page=1`;
    const RELEASES_DOWNLOAD_PREFIX = `https://github.com/${GITHUB_REPO}/releases/download/`;
    const RELEASES_PAGE_PREFIX = `https://github.com/${GITHUB_REPO}/releases/`;
    const CACHE_KEY = "estisketch_latest_release_v1";
    const CACHE_TTL_MS = 15 * 60 * 1000;

    const ASSET_SPECS = {
      deb: {
        ext: ".deb",
        cmdId: "cmd-deb",
        buildCmd: (name) => `sudo apt install ./${name}\nestisketch`,
      },
      appimage: {
        ext: ".appimage",
        cmdId: "cmd-appimage",
        buildCmd: (name) => `chmod +x ${name}\n./${name}`,
      },
      flatpak: {
        ext: ".flatpak",
        cmdId: "cmd-flatpak",
        buildCmd: (name) => `flatpak install ./${name}\nflatpak run io.github.andyswings.EstiSketch`,
      },
      snap: {
        ext: ".snap",
        cmdId: "cmd-snap",
        buildCmd: (name) => `sudo snap install --dangerous ./${name}\nestisketch`,
      },
      windows: {
        ext: ".exe",
        cmdId: "cmd-win",
        buildCmd: (name) => name,
      },
      "macos-universal": {
        ext: ".pkg",
        archPattern: /universal/i,
        cmdId: "cmd-macos",
        buildCmd: (name) => `open ${name}`,
      },
      "macos-arm64": {
        ext: ".pkg",
        archPattern: /(?:arm64|aarch64)/i,
        cmdId: "cmd-macos",
        buildCmd: (name) => `open ${name}`,
      },
      "macos-x86_64": {
        ext: ".pkg",
        archPattern: /(?:x86_64|amd64)/i,
      },
    };

    function pickAsset(assets, ext, archPattern) {
      if (!Array.isArray(assets)) return null;
      const matches = assets.filter(
        (a) =>
          a &&
          typeof a.name === "string" &&
          a.name.toLowerCase().endsWith(ext) &&
          typeof a.browser_download_url === "string" &&
          a.browser_download_url.startsWith(RELEASES_DOWNLOAD_PREFIX)
      );
      if (!matches.length) return null;
      if (archPattern) {
        return matches.find((a) => archPattern.test(a.name)) || null;
      }
      const preferred = matches.find((a) => /(?:amd64|x86_64)/i.test(a.name));
      return preferred || matches[0];
    }

    function formatVersionLabel(tagName) {
      if (typeof tagName !== "string") return "";
      const cleaned = tagName.trim();
      if (!cleaned) return "";
      return cleaned.startsWith("v") ? cleaned : `v${cleaned}`;
    }

    function applyRelease(release) {
      if (!release || typeof release !== "object") return;
      const versionLabel = formatVersionLabel(release.tag_name);
      const releasePageUrl =
        typeof release.html_url === "string" &&
        release.html_url.startsWith(RELEASES_PAGE_PREFIX)
          ? release.html_url
          : null;

      const hasUniversalMac = Boolean(
        pickAsset(release.assets, ASSET_SPECS["macos-universal"].ext, ASSET_SPECS["macos-universal"].archPattern)
      );

      releaseButtons.forEach((btn) => {
        const key = btn.getAttribute("data-release-asset");
        const spec = key ? ASSET_SPECS[key] : null;
        if (!spec) return;

        const asset = pickAsset(release.assets, spec.ext, spec.archPattern);
        if (asset) {
          btn.setAttribute("href", asset.browser_download_url);
          btn.setAttribute("download", asset.name);
          btn.removeAttribute("target");
          btn.setAttribute("title", asset.name);

          const baseLabel = btn.getAttribute("data-base-label") || btn.textContent.trim();
          btn.textContent = versionLabel ? `${baseLabel} (${versionLabel})` : baseLabel;

          if (spec.cmdId && spec.buildCmd) {
            // Prefer the universal macOS command when available; fall back to arm64 on older releases.
            const skipMacCmd = key === "macos-arm64" && hasUniversalMac;
            if (!skipMacCmd) {
              const cmdEl = document.getElementById(spec.cmdId);
              if (cmdEl) {
                cmdEl.textContent = spec.buildCmd(asset.name);
              }
            }
          }
        } else if (releasePageUrl) {
          btn.setAttribute("href", releasePageUrl);
          btn.setAttribute("target", "_blank");
        }
      });
    }

    function readCachedRelease() {
      try {
        const raw = window.sessionStorage && window.sessionStorage.getItem(CACHE_KEY);
        if (!raw) return null;
        const parsed = JSON.parse(raw);
        if (
          parsed &&
          typeof parsed.timestamp === "number" &&
          Date.now() - parsed.timestamp < CACHE_TTL_MS &&
          parsed.release
        ) {
          return parsed.release;
        }
      } catch (_) {
        // ignore storage access or parse failures
      }
      return null;
    }

    function writeCachedRelease(release) {
      try {
        if (window.sessionStorage) {
          window.sessionStorage.setItem(
            CACHE_KEY,
            JSON.stringify({ timestamp: Date.now(), release })
          );
        }
      } catch (_) {
        // ignore storage quota or privacy-mode errors
      }
    }

    async function fetchLatestRelease() {
      const cached = readCachedRelease();
      if (cached) {
        applyRelease(cached);
        return;
      }
      if (typeof window.fetch !== "function") return;

      try {
        const headers = { Accept: "application/vnd.github+json" };
        let res = await window.fetch(RELEASES_API_LATEST, { headers });
        let release = null;

        if (res.ok) {
          release = await res.json();
        } else if (res.status === 404) {
          res = await window.fetch(RELEASES_API_LIST, { headers });
          if (res.ok) {
            const list = await res.json();
            if (Array.isArray(list)) {
              release = list.find((r) => r && !r.draft) || null;
            }
          }
        }

        if (release && !release.draft) {
          writeCachedRelease(release);
          applyRelease(release);
        }
      } catch (_) {
        // Keep static /releases/latest fallback links when offline or rate-limited
      }
    }

    fetchLatestRelease();
  }

  syncLatestReleaseDownloads();

  // Dynamic Latest EstiSketch Pro Release Download Links
  function syncLatestProReleaseDownloads() {
    const proButtons = document.querySelectorAll("[data-pro-release-asset]");
    const proNotesLinks = document.querySelectorAll("[data-pro-release-notes]");
    const proChecksumLinks = document.querySelectorAll("[data-pro-checksums]");
    const proVersionEls = document.querySelectorAll("[data-pro-release-version]");
    if (
      !proButtons.length &&
      !proNotesLinks.length &&
      !proChecksumLinks.length &&
      !proVersionEls.length
    ) {
      return;
    }

    const GITHUB_REPO = "andyswings/estisketch-pro-releases";
    const RELEASES_API_LATEST = `https://api.github.com/repos/${GITHUB_REPO}/releases/latest`;
    const RELEASES_API_LIST = `https://api.github.com/repos/${GITHUB_REPO}/releases?per_page=1`;
    const RELEASES_DOWNLOAD_PREFIX = `https://github.com/${GITHUB_REPO}/releases/download/`;
    const RELEASES_PAGE_PREFIX = `https://github.com/${GITHUB_REPO}/releases/`;
    const CACHE_KEY = "estisketch_pro_latest_release_v1";
    const CACHE_TTL_MS = 15 * 60 * 1000;

    const ASSET_SPECS = {
      universal: {
        versionedPattern: /^estisketch-pro-\d+\.\d+\.\d+-addon\.zip$/i,
        fallbackName: "estisketch-pro-addon.zip",
      },
      macos: {
        versionedPattern: /^estisketch-pro-\d+\.\d+\.\d+-macos-universal2\.zip$/i,
        fallbackName: "estisketch-pro-macos-addon.zip",
      },
    };

    function pickValidAsset(assets, predicate) {
      if (!Array.isArray(assets)) return null;
      return (
        assets.find(
          (a) =>
            a &&
            typeof a.name === "string" &&
            typeof a.browser_download_url === "string" &&
            a.browser_download_url.startsWith(RELEASES_DOWNLOAD_PREFIX) &&
            predicate(a.name)
        ) || null
      );
    }

    function pickProAsset(assets, key) {
      const spec = ASSET_SPECS[key];
      if (!spec) return null;
      return (
        pickValidAsset(assets, (name) => spec.versionedPattern.test(name)) ||
        pickValidAsset(assets, (name) => name.toLowerCase() === spec.fallbackName)
      );
    }

    function formatVersionLabel(tagName) {
      if (typeof tagName !== "string") return "";
      const cleaned = tagName.trim();
      if (!cleaned) return "";
      return cleaned.startsWith("v") ? cleaned : `v${cleaned}`;
    }

    function applyProRelease(release) {
      if (!release || typeof release !== "object") return;
      const versionLabel = formatVersionLabel(release.tag_name);
      const releasePageUrl =
        typeof release.html_url === "string" &&
        release.html_url.startsWith(RELEASES_PAGE_PREFIX)
          ? release.html_url
          : null;

      if (versionLabel) {
        proVersionEls.forEach((el) => {
          el.textContent = versionLabel;
        });
      }

      if (releasePageUrl) {
        proNotesLinks.forEach((link) => {
          link.setAttribute("href", releasePageUrl);
        });
      }

      const checksumsAsset = pickValidAsset(
        release.assets,
        (name) => name.toLowerCase() === "sha256sums.txt"
      );
      if (checksumsAsset) {
        proChecksumLinks.forEach((link) => {
          link.setAttribute("href", checksumsAsset.browser_download_url);
        });
      } else if (releasePageUrl) {
        proChecksumLinks.forEach((link) => {
          link.setAttribute("href", releasePageUrl);
        });
      }

      proButtons.forEach((btn) => {
        const key = btn.getAttribute("data-pro-release-asset");
        const asset = key ? pickProAsset(release.assets, key) : null;
        if (asset) {
          btn.setAttribute("href", asset.browser_download_url);
          btn.setAttribute("download", asset.name);
          btn.removeAttribute("target");
          btn.setAttribute("title", asset.name);

          const baseLabel = btn.getAttribute("data-base-label") || btn.textContent.trim();
          btn.textContent = versionLabel ? `${baseLabel} (${versionLabel})` : baseLabel;
        } else if (releasePageUrl) {
          btn.setAttribute("href", releasePageUrl);
          btn.setAttribute("target", "_blank");
        }
      });
    }

    function readCachedProRelease() {
      try {
        const raw = window.sessionStorage && window.sessionStorage.getItem(CACHE_KEY);
        if (!raw) return null;
        const parsed = JSON.parse(raw);
        if (
          parsed &&
          typeof parsed.timestamp === "number" &&
          Date.now() - parsed.timestamp < CACHE_TTL_MS &&
          parsed.release
        ) {
          return parsed.release;
        }
      } catch (_) {
        // ignore storage access or parse failures
      }
      return null;
    }

    function writeCachedProRelease(release) {
      try {
        if (window.sessionStorage) {
          window.sessionStorage.setItem(
            CACHE_KEY,
            JSON.stringify({ timestamp: Date.now(), release })
          );
        }
      } catch (_) {
        // ignore storage quota or privacy-mode errors
      }
    }

    async function fetchLatestProRelease() {
      const cached = readCachedProRelease();
      if (cached) {
        applyProRelease(cached);
        return;
      }
      if (typeof window.fetch !== "function") return;

      try {
        const headers = { Accept: "application/vnd.github+json" };
        let res = await window.fetch(RELEASES_API_LATEST, { headers });
        let release = null;

        if (res.ok) {
          release = await res.json();
        } else if (res.status === 404) {
          res = await window.fetch(RELEASES_API_LIST, { headers });
          if (res.ok) {
            const list = await res.json();
            if (Array.isArray(list)) {
              release = list.find((r) => r && !r.draft) || null;
            }
          }
        }

        if (release && !release.draft) {
          writeCachedProRelease(release);
          applyProRelease(release);
        }
      } catch (_) {
        // Keep static /releases/latest/download/ fallback links when offline or rate-limited
      }
    }

    fetchLatestProRelease();
  }

  syncLatestProReleaseDownloads();

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeLightbox();
      closeProModal();
    } else if (lightbox && lightbox.classList.contains("open")) {
      if (e.key === "ArrowLeft") {
        stepLightbox(-1);
      } else if (e.key === "ArrowRight") {
        stepLightbox(1);
      }
    }
  });
})();
