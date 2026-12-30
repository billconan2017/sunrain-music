// The player inserts its own panels outside Material-UI.
const stylesheet = `
.react-jinke-music-player-main .music-player-panel {
  background: linear-gradient(102deg, #122e41, #0e2334 55%, #132b3e);
  color: #eff8fc;
  box-shadow: inset 0 1px rgba(145, 211, 211, .2), 0 -8px 32px rgba(3, 12, 22, .3);
}
.react-jinke-music-player-main .music-player-panel .panel-content .rc-slider-rail,
.react-jinke-music-player-mobile-progress .rc-slider-rail { background: #335165; }
.react-jinke-music-player-main .music-player-panel .panel-content .rc-slider-track,
.react-jinke-music-player-mobile-progress .rc-slider-track {
  background: linear-gradient(90deg, #399eab, #72e4cf);
}
.react-jinke-music-player-main .music-player-panel .panel-content .rc-slider-handle,
.react-jinke-music-player-mobile-progress .rc-slider-handle {
  background: #ffbd6b; border: 0; box-shadow: 0 0 0 4px rgba(255, 189, 107, .15);
}
.react-jinke-music-player-main .music-player-panel .panel-content .player-content .play-btn svg {
  color: #72e4cf; font-size: 32px;
}
.react-jinke-music-player-main .music-player-panel .panel-content .player-content .audio-lists-btn {
  background-color: rgba(120,198,215,.1);
}
.react-jinke-music-player-mobile {
  background: radial-gradient(ellipse at 50% 20%, #224b5d, #091725 75%);
  padding-top: max(20px, env(safe-area-inset-top));
  padding-bottom: max(20px, env(safe-area-inset-bottom));
}
.react-jinke-music-player-mobile-toggle .play-btn svg,
.react-jinke-music-player-main svg:hover,
.react-jinke-music-player-main .lyric-btn-active svg,
.react-jinke-music-player-main .audio-item.playing .player-singer,
.audio-lists-panel-content .audio-item.playing,
.audio-lists-panel-content .audio-item.playing svg { color: #72e4cf !important; }
.audio-lists-panel {
  background-color: #102637;
  color: #d9eaf3;
  box-shadow: 0 12px 46px rgba(0,8,14,.46);
}
.audio-lists-panel:not(.audio-lists-panel-mobile) {
  border-radius: 16px; bottom: 90px; max-width: calc(100vw - 42px);
}
.audio-lists-panel-header { box-shadow: none; border-bottom: 1px solid #244152; }
.audio-lists-panel-content .audio-item:nth-child(odd) { background-color: rgba(159,208,231,.035); }
.audio-lists-panel-content .audio-item:hover,
.audio-lists-panel-content .audio-item.playing { background-color: rgba(114,228,207,.09); }
`
export default stylesheet
