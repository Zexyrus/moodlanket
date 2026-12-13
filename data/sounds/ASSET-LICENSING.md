# Sound asset licensing and provenance

Moodlanket is a new native GTK4 application. It does not include Blanket or Moodist application code. The audio files listed below are separate third-party assets; the software license for either upstream application does not replace the license of its audio.

## Moodist sounds

The 84 ambient loops in `moodist/` are copied unchanged from [`remvze/moodist`](https://github.com/remvze/moodist/tree/main/public/sounds), grouped using Moodist's own categories:

- Nature (12)
- Rain (8)
- Animals (16)
- Urban (7)
- Places (16)
- Transport (6)
- Things (16)
- Noise (3)

Moodist's README says that some sounds use the Pixabay Content License and some are CC0, but the upstream repository does not give a per-file creator/license mapping for the bundled sounds. The Moodist software is MIT-licensed; that MIT license does **not** cover these third-party audio assets. Before redistributing or reusing an individual Moodist audio file outside this application, check its current upstream/source license. Do not assume that the entire sound set is CC0 or MIT-licensed.

The Moodist software license notice is preserved in [`MOODIST-MIT-LICENSE.txt`](MOODIST-MIT-LICENSE.txt). Upstream: <https://github.com/remvze/moodist>.

## Blanket legacy sounds

The 14 `.ogg` files in `legacy/` are the original Blanket sounds. They are kept in the `Legacy` category and copied from [`rafaelmardojai/blanket`](https://github.com/rafaelmardojai/blanket/tree/master/data/resources/sounds). The upstream attribution table is reproduced below; please retain it when redistributing these files.

| Sound | Creator | Editor | License |
| --- | --- | --- | --- |
| Birds | [kvgarlic](https://freesound.org/people/kvgarlic/sounds/156826/) | Porrumentzio | CC0 |
| Boat | [Falcet](https://freesound.org/people/Falcet/sounds/439365/) | Porrumentzio | CC0 |
| City | [gezortenplotz](https://freesound.org/people/gezortenplotz/sounds/44796/) | Porrumentzio | CC BY |
| Coffee Shop | [stephan](https://soundbible.com/1664-Restaurant-Ambiance.html) | — | Public Domain |
| Fireplace | [ezwa](https://soundbible.com/1543-Fireplace.html) | — | Public Domain |
| Pink noise | [Omegatron](https://es.wikipedia.org/wiki/Archivo:Pink_noise.ogg) | — | CC BY-SA |
| Rain | [alex36917](https://freesound.org/people/alex36917/sounds/524605/) | Porrumentzio | CC BY |
| Summer night | [Lisa Redfern](https://soundbible.com/2083-Crickets-Chirping-At-Night.html) | — | Public Domain |
| Storm | [Digifish music](https://freesound.org/people/digifishmusic/sounds/41739/) | Porrumentzio | CC BY |
| Stream | [gluckose](https://freesound.org/people/gluckose/sounds/333987/) | — | CC0 |
| Train | [SDLx](https://freesound.org/people/SDLx/sounds/259988/) | — | CC BY 3.0 |
| Waves | [Luftrum](https://freesound.org/people/Luftrum/sounds/48412/) | Porrumentzio | CC BY |
| White noise | [Jorge Stolfi](https://commons.wikimedia.org/w/index.php?title=File%3AWhite-noise-sound-20sec-mono-44100Hz.ogg) | — | CC BY-SA |
| Wind | [felix.blume](https://freesound.org/people/felix.blume/sounds/217506/) | Porrumentzio | CC0 |

Blanket's sound-editing attribution and source note: <https://github.com/rafaelmardojai/blanket/blob/master/SOUNDS_LICENSING.md>.
