(function () {
  "use strict";

  function showFeedback(quiz, correct) {
    var feedback = quiz.querySelector(".feedback");
    if (!feedback) return;
    feedback.textContent = correct
      ? "Correct. " + (quiz.dataset.explainCorrect || "")
      : "Not quite. " + (quiz.dataset.explainWrong || "");
  }

  function answer(quiz, button) {
    var correct = button.dataset.key === quiz.dataset.correct;
    var options = quiz.querySelectorAll(".option");

    options.forEach(function (option) {
      option.disabled = true;
      if (option.dataset.key === quiz.dataset.correct) {
        option.classList.add("is-correct");
      } else if (option === button) {
        option.classList.add("is-wrong");
      }
    });

    showFeedback(quiz, correct);
  }

  function init(quiz) {
    quiz.querySelectorAll(".option").forEach(function (button) {
      button.addEventListener("click", function () { answer(quiz, button); });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll(".quiz").forEach(init);
  });
})();
