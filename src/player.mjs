/** Shared transport, independent of DOM. The standalone viewer embeds this function. */
export function makePlayer(last, render, playing, delay, later = setTimeout, cancel = clearTimeout) {
  let index = last,
    timer = null;
  function stop() {
    if (timer !== null) cancel(timer);
    timer = null;
    playing(false);
  }
  function seek(i) {
    index = Math.max(0, Math.min(last, Math.round(i)));
    render(index);
  }
  function queue() {
    if (index === last) return stop();
    playing(true);
    timer = later(() => {
      timer = null;
      seek(index + 1);
      queue();
    }, delay());
  }
  function toggle() {
    if (timer !== null) return stop();
    if (index === last) seek(0);
    queue();
  }
  function step(i) {
    stop();
    seek(i);
  }
  function changeSpeed() {
    if (timer !== null) {
      stop();
      queue();
    }
  }
  step(last);
  return {
    toggle,
    step,
    changeSpeed,
    shift(by) {
      step(index + by);
    },
  };
}
