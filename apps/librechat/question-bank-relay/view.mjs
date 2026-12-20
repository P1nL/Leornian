export const relayView = `<section id="relay-mesh" lang="zh-CN" aria-label="出题协作图">
  <section class="stage" data-stage aria-label="可拖动的十角色关系网">
    <canvas class="field" data-field role="img" aria-label="十个角色沿不规则多边形排列，亮线表示当前交接。"></canvas>
    <div class="roles" data-roles role="group" aria-label="边缘角色"></div>
  </section>
  <div class="relay-detail">
    <section class="transport" data-in aria-label="生题消息">
      <div class="caption">
        <span class="ordinal" data-count></span><strong data-who></strong><span class="phase" data-phase></span>
      </div>
      <p class="message" data-message aria-live="polite" aria-atomic="true"></p>
      <div class="controls">
        <button class="play" data-play type="button" aria-label="播放消息"><svg class="play-symbol" viewBox="0 0 24 24"
          fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"
          aria-hidden="true"><path class="play-icon" d="m8 5 12 7-12 7z"/><path class="pause-icon" d="M9 5v14m6-14v14"/></svg></button>
        <button class="follow" data-follow type="button" aria-pressed="true" hidden>直播中</button>
        <span class="replay-label" data-replay hidden>回放</span>
        <div class="timeline">
          <div class="rail" aria-hidden="true"><span class="travel"></span><span class="ticks"></span><span class="thumb"></span></div>
          <input type="range" min="0" step=".01" value="0" data-time aria-label="消息时间轴">
        </div>
        <span class="clock" data-clock aria-hidden="true"></span>
      </div>
    </section>
    <section class="sequence" aria-labelledby="relay-sequence-title">
      <header class="seq-head">
        <h3 id="relay-sequence-title">消息时序</h3>
        <div class="seq-heads" data-seq-heads role="list" aria-label="十个角色"></div>
      </header>
      <div class="seq-window" data-seq-window>
        <div class="seq-sheet">
          <div class="seq-guides" data-seq-guides aria-hidden="true"></div>
          <ol class="seq-list" data-seq-list aria-label="已发消息"></ol>
        </div>
      </div>
    </section>
  </div>
</section>`;
