/*
 * 二手書交易平台：頁面上的小型互動。全部是「加分」功能，沒有 JS 時頁面一樣能完成操作：
 *   - 照片相簿：沒有 JS 時可以左右滑動、點縮圖跳到該張；有 JS 時加上箭頭與目前張數
 *   - 照片上傳區：原生檔案欄位本身就能點選與拖曳；有 JS 時顯示縮圖與張數、大小提醒
 */
(function () {
  "use strict";

  /* ---------- 照片相簿 ---------- */
  document.querySelectorAll("[data-gallery]").forEach(function (gallery) {
    var track = gallery.querySelector("[data-gallery-track]");
    if (!track) return;
    var slides = Array.prototype.slice.call(track.children);
    var thumbs = Array.prototype.slice.call(gallery.querySelectorAll("[data-gallery-thumb]"));
    var prev = gallery.querySelector("[data-gallery-prev]");
    var next = gallery.querySelector("[data-gallery-next]");
    var indexLabel = gallery.querySelector("[data-gallery-index]");
    var current = 0;

    function show(index, smooth) {
      index = Math.max(0, Math.min(slides.length - 1, index));
      track.scrollTo({ left: slides[index].offsetLeft, behavior: smooth === false ? "auto" : "smooth" });
    }

    function update() {
      var index = Math.round(track.scrollLeft / Math.max(1, track.clientWidth));
      current = index;
      thumbs.forEach(function (thumb, i) {
        if (i === index) thumb.setAttribute("aria-current", "true");
        else thumb.removeAttribute("aria-current");
      });
      if (indexLabel) indexLabel.textContent = String(index + 1);
      if (prev) prev.disabled = index === 0;
      if (next) next.disabled = index === slides.length - 1;
    }

    var ticking = false;
    track.addEventListener("scroll", function () {
      if (ticking) return;
      ticking = true;
      window.requestAnimationFrame(function () {
        update();
        ticking = false;
      });
    });

    thumbs.forEach(function (thumb) {
      thumb.addEventListener("click", function (event) {
        event.preventDefault(); // 不讓頁面跳到錨點，只捲動相簿
        show(Number(thumb.getAttribute("data-gallery-thumb")));
      });
    });
    if (prev) prev.addEventListener("click", function () { show(current - 1); });
    if (next) next.addEventListener("click", function () { show(current + 1); });

    track.addEventListener("keydown", function (event) {
      if (event.key === "ArrowLeft") { event.preventDefault(); show(current - 1); }
      if (event.key === "ArrowRight") { event.preventDefault(); show(current + 1); }
    });

    update();
  });

  /* ---------- 照片上傳區 ---------- */
  var ACCEPTED = ["image/jpeg", "image/png", "image/webp"];

  document.querySelectorAll("[data-dropzone]").forEach(function (zone) {
    var input = zone.querySelector('input[type="file"]');
    if (!input) return;
    var summary = zone.querySelector(".dropzone-summary");
    var list = zone.querySelector(".dropzone-thumbs");
    var maxFiles = Number(zone.getAttribute("data-max-files") || 5);
    var maxBytes = Number(zone.getAttribute("data-max-bytes") || 5 * 1024 * 1024);
    var urls = [];

    ["dragenter", "dragover"].forEach(function (name) {
      zone.addEventListener(name, function () { zone.classList.add("is-dragover"); });
    });
    ["dragleave", "drop"].forEach(function (name) {
      zone.addEventListener(name, function () { zone.classList.remove("is-dragover"); });
    });

    input.addEventListener("change", function () {
      urls.forEach(function (url) { URL.revokeObjectURL(url); });
      urls = [];
      list.innerHTML = "";
      var files = Array.prototype.slice.call(input.files || []);
      zone.classList.toggle("has-files", files.length > 0);
      if (!files.length) return;

      var problems = [];
      files.forEach(function (file) {
        var item = document.createElement("li");
        var bad = false;
        if (ACCEPTED.indexOf(file.type) === -1) { bad = true; problems.push("「" + file.name + "」不是 JPEG、PNG 或 WebP"); }
        else if (file.size > maxBytes) { bad = true; problems.push("「" + file.name + "」超過 5 MB"); }
        if (bad) item.className = "is-bad";
        if (ACCEPTED.indexOf(file.type) !== -1) {
          var img = document.createElement("img");
          var url = URL.createObjectURL(file);
          urls.push(url);
          img.src = url;
          img.alt = "";
          item.appendChild(img);
        }
        item.title = file.name;
        list.appendChild(item);
      });
      if (files.length > maxFiles) problems.unshift("最多 " + maxFiles + " 張，目前選了 " + files.length + " 張");

      summary.classList.toggle("is-bad", problems.length > 0);
      summary.textContent = problems.length
        ? "請重新選擇：" + problems.join("；") + "。"
        : "已選擇 " + files.length + " 張照片，可以再點一次重新選擇。";
    });
  });
})();
