  /* Configure SVG motion once: each animateMotion holds at its start for data-d seconds,
     then moves for data-t seconds and freezes at the at-rest position drawn in the SVG.
     The markup carries begin="indefinite"; nothing starts until play() passes the motion guard. */
  [].forEach.call(document.querySelectorAll('animateMotion'), function (a) {
    var d = parseFloat(a.getAttribute('data-d')) || 0;
    var t = parseFloat(a.getAttribute('data-t')) || 2;
    var lin = a.getAttribute('data-linear') === '1';
    var tot = d + t;
    a.setAttribute('dur', tot + 's');
    a.setAttribute('fill', 'freeze');
    a.setAttribute('calcMode', lin ? 'linear' : 'spline');
    if (d > 0) {
      a.setAttribute('keyTimes', '0;' + (d / tot).toFixed(4) + ';1');
      a.setAttribute('keyPoints', '0;0;1');
      if (!lin) a.setAttribute('keySplines', '0 0 1 1;.4 0 .2 1');
    } else {
      a.setAttribute('keyTimes', '0;1');
      a.setAttribute('keyPoints', '0;1');
      if (!lin) a.setAttribute('keySplines', '.4 0 .2 1');
    }
  });
