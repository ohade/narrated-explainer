(function (root) {
  'use strict';

  function indexAt(list, time) {
    for (var k = list.length - 1; k >= 0; k--) if (list[k].t <= time) return k;
    return -1;
  }

  function freezeSVG(slide) {
    if (!slide || !slide.classList.contains('hl')) return;
    slide.classList.remove('play');
    [].forEach.call(slide.querySelectorAll('svg'), function (svg) {
      if (typeof svg.pauseAnimations === 'function') svg.pauseAnimations();
    });
  }

  var clock = { indexAt: indexAt, freezeSVG: freezeSVG };
  root.DeckAudioClock = clock;
  if (typeof module !== 'undefined' && module.exports) module.exports = clock;
})(globalThis);
