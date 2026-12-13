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

  // Lightbox Modal for Feature Cards
  const lightbox = document.getElementById("lightbox");
  const lightboxImg = document.getElementById("lightbox-img");
  const lightboxCaption = document.getElementById("lightbox-caption");
  const lightboxClose = document.getElementById("lightbox-close");

  function openLightbox(src, caption) {
    if (!lightbox || !lightboxImg || !lightboxCaption) return;
    lightboxImg.src = src;
    lightboxImg.alt = caption;
    lightboxCaption.textContent = caption;
    lightbox.classList.add("open");
  }

  function closeLightbox() {
    if (!lightbox) return;
    lightbox.classList.remove("open");
  }

  document.querySelectorAll("[data-lightbox-src]").forEach((card) => {
    card.addEventListener("click", () => {
      const img = card.querySelector("img");
      const src = img ? img.src : card.getAttribute("data-lightbox-src");
      const caption = card.getAttribute("data-lightbox-caption") || "";
      openLightbox(src, caption);
    });
  });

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

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeLightbox();
      closeProModal();
    }
  });
})();
