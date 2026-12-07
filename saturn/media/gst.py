"""Vidéo avec GStreamer : assemblage de pistes, coupe, compression, GIF.

Fonctions bloquantes : à appeler hors de la boucle asyncio (``asyncio.to_thread``).
Sortie en WebM (VP8 + Opus) ou MKV (VP8 + une piste Opus par source son).
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gst  # noqa: E402

Gst.init(None)

SECOND = Gst.SECOND
#: Garde-fou : au-delà, un traitement est arrêté plutôt que de bloquer sans fin.
LIMIT_SECONDS = 3600


class MediaError(RuntimeError):
    pass


def _element(kind: str, **props) -> Gst.Element:
    element = Gst.ElementFactory.make(kind, None)
    if element is None:
        raise MediaError(f"Élément GStreamer absent : {kind}")
    for key, value in props.items():
        element.set_property(key.replace("_", "-"), value)
    return element


def _wait(pipeline: Gst.Pipeline, timeout: float = LIMIT_SECONDS) -> None:
    """Joue le pipeline jusqu'à la fin du flux ; lève MediaError en cas d'erreur."""
    bus = pipeline.get_bus()
    try:
        pipeline.set_state(Gst.State.PLAYING)
        message = bus.timed_pop_filtered(int(timeout * SECOND), Gst.MessageType.EOS | Gst.MessageType.ERROR)
        if message is None:
            raise MediaError("Traitement trop long, arrêté")
        if message.type == Gst.MessageType.ERROR:
            error, _debug = message.parse_error()
            raise MediaError(error.message)
    finally:
        pipeline.set_state(Gst.State.NULL)


def duration(source: Path) -> float:
    """Durée en secondes (0 si inconnue)."""
    pipeline = Gst.parse_launch("filesrc name=src ! decodebin ! fakesink")
    pipeline.get_by_name("src").set_property("location", str(source))
    try:
        pipeline.set_state(Gst.State.PAUSED)
        pipeline.get_state(10 * SECOND)
        ok, value = pipeline.query_duration(Gst.Format.TIME)
        return value / SECOND if ok and value > 0 else 0.0
    finally:
        pipeline.set_state(Gst.State.NULL)


def mux(video: Path, audio: list[Path], target: Path) -> Path:
    """Vidéo (WebM, MP4… : le Shell choisit son encodeur) et sons WAV réunis dans un MKV, une piste
    par son, sans réencoder l'image."""
    pipeline = Gst.Pipeline()
    muxer = _element("matroskamux")
    sink = _element("filesink", location=str(target))
    pipeline.add(muxer)
    pipeline.add(sink)
    muxer.link(sink)
    source = _element("filesrc", location=str(video))
    demux = _element("parsebin")
    pipeline.add(source)
    pipeline.add(demux)
    source.link(demux)

    # La piste vidéo est réservée avant de jouer : le multiplexeur refuse une piste arrivée
    # après celles du son.
    video_queue = _element("queue")
    pipeline.add(video_queue)
    video_queue.get_static_pad("src").link(muxer.request_pad_simple("video_%u"))

    def video_pad(_demux: Gst.Element, pad: Gst.Pad) -> None:
        caps = pad.get_current_caps() or pad.query_caps()
        sink = video_queue.get_static_pad("sink")
        if caps.get_structure(0).get_name().startswith("video/") and not sink.is_linked():
            pad.link(sink)

    demux.connect("pad-added", video_pad)
    for wav in audio:
        chain = [_element("filesrc", location=str(wav)), _element("wavparse"), _element("audioconvert"),
                 _element("audioresample"), _element("opusenc"), _element("queue")]
        for element in chain:
            pipeline.add(element)
        for first, second in zip(chain, chain[1:]):
            first.link(second)
        chain[-1].get_static_pad("src").link(muxer.request_pad_simple("audio_%u"))
    _wait(pipeline)
    return target


def _window(pad: Gst.Pad, first: Gst.Element, start: float | None, end: float | None) -> None:
    """Coupe sans saut (un multiplexeur a déjà écrit son en-tête) : ce qui précède ``start`` est
    jeté et la fin du flux est annoncée après ``end``. Les horodatages ne sont pas recalés (un
    encodeur VP8 refuse les images décalées d'un flux H.264) : le conteneur part du début gardé."""
    if not start and not end:
        return
    begin = int((start or 0) * SECOND)
    stop = int(end * SECOND) if end else None
    finished = [False]

    def probe(_pad: Gst.Pad, info: Gst.PadProbeInfo) -> Gst.PadProbeReturn:
        buffer = info.get_buffer()
        if finished[0]:
            return Gst.PadProbeReturn.DROP
        pts = buffer.pts if buffer.pts != Gst.CLOCK_TIME_NONE else buffer.dts
        if pts != Gst.CLOCK_TIME_NONE and pts < begin:
            return Gst.PadProbeReturn.DROP
        if stop is not None and pts != Gst.CLOCK_TIME_NONE and pts >= stop:
            finished[0] = True
            first.get_static_pad("sink").send_event(Gst.Event.new_eos())
            return Gst.PadProbeReturn.DROP
        return Gst.PadProbeReturn.OK

    pad.add_probe(Gst.PadProbeType.BUFFER, probe)


def _transcoder(source: Path, target: Path, *, width: int | None, bitrate: int | None, audio: bool,
                video_sink: Callable[[Gst.Pipeline], Gst.Element] | None = None, fps: int | None = None,
                start: float | None = None, end: float | None = None) -> Gst.Pipeline:
    pipeline = Gst.Pipeline()
    src = _element("filesrc", location=str(source))
    decode = _element("decodebin", name="decode")
    pipeline.add(src)
    pipeline.add(decode)
    src.link(decode)
    muxer = None
    if video_sink is None:
        muxer = _element("webmmux" if target.suffix == ".webm" else "matroskamux")
        sink = _element("filesink", location=str(target))
        pipeline.add(muxer)
        pipeline.add(sink)
        muxer.link(sink)

    def chain(elements: list[Gst.Element]) -> Gst.Element:
        for element in elements:
            pipeline.add(element)
            element.sync_state_with_parent()
        for first, second in zip(elements, elements[1:]):
            first.link(second)
        return elements[-1]

    def pad_added(_decode: Gst.Element, pad: Gst.Pad) -> None:
        kind = (pad.get_current_caps() or pad.query_caps()).get_structure(0).get_name()
        if kind.startswith("video/"):
            caps = "video/x-raw"
            if width:
                caps += f",width={width},pixel-aspect-ratio=1/1"
            steps = [_element("queue"), _element("videoconvert"), _element("videoscale")]
            if fps:
                steps.append(_element("videorate"))
                caps += f",framerate={fps}/1"
            steps.append(_element("capsfilter", caps=Gst.Caps.from_string(caps)))
            if video_sink is not None:
                steps += [_element("videoconvert"), video_sink(pipeline)]
                chain(steps)
                pad.link(steps[0].get_static_pad("sink"))
                return
            encoder = _element("vp8enc", deadline=1, cpu_used=4, threads=4, end_usage=1, keyframe_max_dist=150)
            if bitrate:
                encoder.set_property("target-bitrate", bitrate)
            steps += [encoder, _element("queue")]
            last = chain(steps)
            last.get_static_pad("src").link(muxer.request_pad_simple("video_%u"))
            pad.link(steps[0].get_static_pad("sink"))
            _window(pad, steps[0], start, end)
        elif kind.startswith("audio/") and audio and muxer is not None:
            steps = [_element("queue"), _element("audioconvert"), _element("audioresample"), _element("opusenc"), _element("queue")]
            last = chain(steps)
            last.get_static_pad("src").link(muxer.request_pad_simple("audio_%u"))
            pad.link(steps[0].get_static_pad("sink"))
            _window(pad, steps[0], start, end)

    decode.connect("pad-added", pad_added)
    return pipeline


def _seek(pipeline: Gst.Pipeline, start: float | None, end: float | None) -> None:
    """Se place sur [start, end] avant de jouer (pipeline déjà en pause). Le saut va au décodeur :
    un multiplexeur ne laisse pas remonter les sauts."""
    if not start and not end:
        return
    decode = pipeline.get_by_name("decode")
    stop_type = Gst.SeekType.SET if end else Gst.SeekType.NONE
    decode.seek(1.0, Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE,
                  Gst.SeekType.SET, int((start or 0) * SECOND), stop_type, int((end or 0) * SECOND) if end else -1)


def _preroll(pipeline: Gst.Pipeline) -> None:
    pipeline.set_state(Gst.State.PAUSED)
    result, _state, _pending = pipeline.get_state(15 * SECOND)
    if result == Gst.StateChangeReturn.FAILURE:
        pipeline.set_state(Gst.State.NULL)
        raise MediaError("Fichier illisible")


def transcode(source: Path, target: Path, *, start: float | None = None, end: float | None = None,
              width: int | None = None, bitrate: int | None = None, audio: bool = True) -> Path:
    """Coupe (start, end en secondes), réduit (largeur, débit en bit/s) : WebM ou MKV selon ``target``."""
    if start is not None and end is not None and end <= start:
        raise MediaError("La fin doit venir après le début")
    pipeline = _transcoder(source, target, width=width, bitrate=bitrate, audio=audio, start=start, end=end)
    _wait(pipeline)
    return target


def to_gif(source: Path, target: Path, *, width: int = 640, fps: int = 10, start: float | None = None,
           end: float | None = None, max_seconds: float = 30) -> Path:
    """Images décodées une à une et réduites à 256 couleurs : la mémoire reste raisonnable."""
    from PIL import Image

    frames: list[Image.Image] = []
    size: list[int] = []

    def sink(_pipeline: Gst.Pipeline) -> Gst.Element:
        appsink = _element("appsink", emit_signals=True, sync=False,
                           caps=Gst.Caps.from_string("video/x-raw,format=RGB"))

        def sample(element: Gst.Element) -> Gst.FlowReturn:
            got = element.emit("pull-sample")
            if len(frames) >= max_seconds * fps:
                return Gst.FlowReturn.EOS
            structure = got.get_caps().get_structure(0)
            w, h = structure.get_value("width"), structure.get_value("height")
            buffer = got.get_buffer()
            ok, info = buffer.map(Gst.MapFlags.READ)
            if ok:
                try:
                    stride = len(info.data) // h
                    image = Image.frombuffer("RGB", (w, h), bytes(info.data), "raw", "RGB", stride, 1)
                    frames.append(image.convert("P", palette=Image.Palette.ADAPTIVE, colors=256))
                    size[:] = [w, h]
                finally:
                    buffer.unmap(info)
            return Gst.FlowReturn.OK

        appsink.connect("new-sample", sample)
        return appsink

    pipeline = _transcoder(source, target, width=width, bitrate=None, audio=False, video_sink=sink, fps=fps)
    _preroll(pipeline)
    _seek(pipeline, start, end if end else (start or 0) + max_seconds)
    _wait(pipeline)
    if not frames:
        raise MediaError("Aucune image lue dans la vidéo")
    frames[0].save(target, save_all=True, append_images=frames[1:], duration=round(1000 / fps), loop=0, optimize=True)
    return target


def free_name(folder: Path, stem: str, suffix: str) -> Path:
    for number in range(1, 1000):
        target = folder / (f"{stem}{suffix}" if number == 1 else f"{stem} ({number}){suffix}")
        if not target.exists():
            return target
    raise MediaError("Aucun nom libre")

