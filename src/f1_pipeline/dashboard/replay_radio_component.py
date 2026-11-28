RADIO_JS = """
function mountRadio({query, data, escapeHtml, formatTime, isPlaying}) {
  const player = query('.radio-audio')
  const list = query('.radio-clips')
  const filter = query('.radio-filter')
  const auto = query('.radio-auto')
  const mute = query('.radio-mute')
  const skip = query('.radio-skip')
  const volume = query('.radio-volume')
  const status = query('.radio-status')
  const clips = (data.team_radio || []).map(clip => ({
    ...clip,
    timestamp: Date.parse(clip.event_time),
    released: Date.parse(clip.available_at),
    transcriptTime: Date.parse(clip.transcript?.available_at),
  })).sort((a, b) => a.released - b.released || a.timestamp - b.timestamp)
  let time = -Infinity
  let current = null
  let queue = []
  let revision = 0
  let lastList = null

  filter.value = data.focus_driver == null ? 'all' : 'team'
  if (data.focus_driver == null) {
    filter.querySelector('[value="team"]').disabled = true
    filter.querySelector('[value="driver"]').disabled = true
  }
  player.volume = Number(volume.value)
  auto.checked = false
  player.muted = false
  mute.setAttribute('aria-pressed', 'false')
  mute.textContent = 'Mute'

  function matches(clip) {
    return filter.value === 'all' || clip.driver_number === data.focus_driver
      || (filter.value === 'team' && data.focus_team && clip.team === data.focus_team)
  }

  function render(playhead) {
    time = playhead
    const visible = clips.filter(clip => clip.released <= time && matches(clip)).reverse()
    const markup = visible.map(clip => {
      const transcript = clip.transcriptTime <= time
        ? `<div class="radio-transcript"><small>Automatic transcript</small><br>${escapeHtml(clip.transcript.text)}</div>`
        : ''
      return `<div class="radio-clip"><button type="button" class="radio-play" data-clip="${escapeHtml(clip.clip_id)}" aria-label="Play team radio for ${escapeHtml(clip.name)}">Play</button><span><b>${escapeHtml(clip.name)}</b> · ${escapeHtml(formatTime(clip.timestamp))}</span>${transcript}</div>`
    }).join('') || '<div class="empty">No team radio clips released for this view.</div>'
    if (markup !== lastList) {
      list.innerHTML = markup
      lastList = markup
    }
  }

  function stop() {
    revision += 1
    current = null
    player.pause()
    if (player.hasAttribute('src')) {
      player.removeAttribute('src')
      player.load()
    }
    skip.disabled = true
    status.textContent = ''
  }

  function clear() {
    queue = []
    stop()
  }

  function playAudio() {
    const attempt = ++revision
    player.play().catch(error => {
      if (attempt !== revision) return
      clear()
      status.textContent = error.name === 'NotAllowedError'
        ? 'Browser blocked automatic audio. Select Play on a clip.'
        : 'Audio is unavailable for this clip.'
      if (error.name === 'NotAllowedError') auto.checked = false
    })
  }

  function start(clip, automatic) {
    stop()
    current = {clip, automatic}
    player.src = `data:audio/mpeg;base64,${clip.audio}`
    skip.disabled = false
    status.textContent = automatic ? `Playing ${clip.name} · Replay 1×` : `Playing ${clip.name}`
    playAudio()
  }

  function playNext() {
    if (!current && auto.checked && !player.muted && isPlaying() && queue.length) {
      start(queue.shift(), true)
    }
  }

  function advance(from, to) {
    if (!auto.checked || player.muted) return to
    const crossed = clips.filter(clip => clip.released > from && clip.released <= to && matches(clip))
    const next = !current && !queue.length && crossed.length ? crossed[0].released : to
    queue.push(...crossed.filter(clip => clip.released <= next))
    playNext()
    return next
  }

  list.onclick = event => {
    const button = event.target.closest('button[data-clip]')
    if (!button) return
    const clip = clips.find(item => item.clip_id === button.dataset.clip)
    if (clip && clip.released <= time && matches(clip)) start(clip, false)
  }
  filter.onchange = () => { clear(); render(time) }
  auto.onchange = () => { if (!auto.checked && current?.automatic) clear(); else queue = [] }
  volume.oninput = () => { player.volume = Number(volume.value) }
  mute.onclick = () => {
    player.muted = !player.muted
    mute.setAttribute('aria-pressed', String(player.muted))
    mute.textContent = player.muted ? 'Unmute' : 'Mute'
    if (player.muted) clear()
  }
  skip.onclick = () => { stop(); playNext() }
  player.onended = () => { stop(); playNext() }
  player.onerror = () => {
    if (!current || !player.error) return
    stop()
    status.textContent = 'Audio is unavailable for this clip.'
    playNext()
  }

  return {
    advance, clear, render,
    slow: () => current?.automatic === true,
    togglePlayback: playing => {
      if (!current?.automatic) {
        if (playing) playNext()
        return
      }
      if (playing) playAudio()
      else { revision += 1; player.pause() }
    },
  }
}
"""
