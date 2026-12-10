# VoiceStateIndicator

Shows the state of a voice session, always with an icon and a word, announced through a polite live region.

- States: idle, connecting, listening, thinking, speaking, stopped and error.
- A live microphone is ember: the listening pill on `ember-wash`, and the mic button filled `ember` with an `on-ember` icon.
- Speaking can be interrupted at any time. A spoken "yes" never posts (VOI-07).
- Under reduced motion nothing pulses.
