/** Enhances the index filters and the copy buttons; the pages work without it. */
(function () {
  var form = document.getElementById("filters");
  if (form) {
    var cards = Array.prototype.slice.call(document.querySelectorAll("[data-card]"));
    var fields = ["category", "platform", "flow", "publisher", "tag"];
    var q = form.elements.q;
    var count = document.getElementById("count");
    var empty = document.getElementById("empty");
    var params = new URLSearchParams(location.search);
    q.value = params.get("q") || "";
    fields.forEach(function (name) {
      var select = form.elements[name];
      var wanted = params.get(name) || "";
      if (Array.prototype.some.call(select.options, function (o) { return o.value === wanted; })) select.value = wanted;
    });
    var apply = function () {
      var terms = q.value.toLowerCase().split(/\s+/).filter(Boolean);
      var shown = 0;
      cards.forEach(function (card) {
        var ok = terms.every(function (t) { return card.dataset.search.indexOf(t) !== -1; });
        fields.forEach(function (name) {
          var value = form.elements[name].value;
          if (!value) return;
          var have = name === "tag" ? card.dataset.tags.split("\n") : [card.dataset[name]];
          if (have.indexOf(value) === -1) ok = false;
        });
        card.hidden = !ok;
        if (ok) shown += 1;
      });
      count.textContent = shown + " of " + cards.length + " templates";
      empty.hidden = shown !== 0;
      var next = new URLSearchParams();
      if (q.value) next.set("q", q.value);
      fields.forEach(function (name) { if (form.elements[name].value) next.set(name, form.elements[name].value); });
      var query = next.toString();
      history.replaceState(null, "", location.pathname + (query ? "?" + query : ""));
    };
    form.addEventListener("input", apply);
    form.addEventListener("submit", function (e) { e.preventDefault(); });
    form.addEventListener("reset", function () { setTimeout(apply, 0); });
    form.hidden = false;
    apply();
  }
  Array.prototype.forEach.call(document.querySelectorAll("button[data-copy]"), function (button) {
    button.hidden = false;
    button.addEventListener("click", function () {
      var value = button.parentNode.querySelector("pre").textContent;
      var done = function () {
        button.textContent = "Copied";
        setTimeout(function () { button.textContent = "Copy"; }, 1800);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(value).then(done, function () { button.textContent = "Select and copy"; });
      } else {
        var area = document.createElement("textarea");
        area.value = value;
        document.body.appendChild(area);
        area.select();
        try { document.execCommand("copy"); done(); } catch (e) { button.textContent = "Select and copy"; }
        document.body.removeChild(area);
      }
    });
  });
})();
