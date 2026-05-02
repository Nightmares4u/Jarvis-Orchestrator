(function () {
  "use strict";

  const button = document.getElementById("bump-button");
  const count = document.getElementById("count");
  if (!button || !count) {
    return;
  }

  let value = 0;
  button.addEventListener("click", function () {
    value += 1;
    count.textContent = String(value);
  });
})();
