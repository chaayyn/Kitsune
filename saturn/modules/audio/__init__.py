from saturn.module import Category, ModuleInfo

MANIFEST = ModuleInfo(
    id="audio",
    name="Volume",
    description="Volume de la sortie audio, par PipeWire ou PulseAudio.",
    category=Category.SOUND,
    entrypoint=".module:AudioModule",
    default_enabled=True,
    icon="volume",
)
