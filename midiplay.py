#!/bin/env python3
import argparse
import time
import mido


def main():
    parser = argparse.ArgumentParser(description="Loop a MIDI file over ALSA with BPM & transpose.")
    parser.add_argument("midi_file", help="Path to .mid file")
    parser.add_argument("--port", help="Substring of ALSA output port name (lists ports if omitted)")
    parser.add_argument("--bpm", type=float, help="Play at a constant BPM (overrides file tempo)")
    parser.add_argument("--tempo-scale", type=float, default=1.0, help="Speed multiplier (1.0 = original)")
    parser.add_argument("--transpose", type=int, default=0, help="Semitone shift (e.g., -2 or +5)")
    parser.add_argument("--drums", action="store_true", help="Also transpose MIDI channel 9 (percussion)")
    args = parser.parse_args()

    outputs = mido.get_output_names()
    if not outputs:
        raise RuntimeError("No ALSA/MIDI output ports found.")

    if not args.port:
        print("Available output ports:")
        for name in outputs:
            print(f"  - {name}")
        return

    port_name = next((p for p in outputs if args.port.lower() in p.lower()), None)
    if not port_name:
        raise ValueError(f"No port matching '{args.port}'. Available: {outputs}")

    mid = mido.MidiFile(args.midi_file)
    # Merge tracks so notes and tempo changes stay aligned in time
    merged = list(mido.merge_tracks(mid.tracks))

    # Extract initial tempo from file if present (default 120 BPM = 500,000 us/beat)
    file_tempo_us = 500_000
    for msg in merged:
        if msg.type == "set_tempo":
            file_tempo_us = msg.tempo
            break

    target_tempo_us = mido.bpm2tempo(args.bpm) if args.bpm else file_tempo_us
    tempo_ratio = target_tempo_us / file_tempo_us

    print(
        f"Playing '{args.midi_file}' -> '{port_name}' | "
        f"BPM={mido.tempo2bpm(target_tempo_us):.1f} | transpose={args.transpose:+d}"
    )
    print("Press Ctrl+C to stop.")

    try:
        with mido.open_output(port_name) as outport:
            while True:
                for msg in merged:
                    if msg.type == "set_tempo" and not args.bpm:
                        # Follow mid-song tempo changes when --bpm is not forced
                        tempo_ratio = msg.tempo / file_tempo_us

                    # Convert delta ticks to seconds using target tempo and speed scale
                    seconds_per_tick = (target_tempo_us / 1_000_000.0) / mid.ticks_per_beat
                    if not args.bpm and msg.type == "set_tempo":
                        current_us = msg.tempo
                        seconds_per_tick = (current_us / 1_000_000.0) / mid.ticks_per_beat

                    delay = (msg.time * seconds_per_tick) / args.tempo_scale
                    if delay > 0:
                        time.sleep(delay)

                    if msg.is_meta:
                        continue

                    out_msg = msg.copy()
                    if out_msg.type in ("note_on", "note_off"):
                        if args.drums or out_msg.channel != 9:
                            out_msg.note = max(0, min(127, out_msg.note + args.transpose))

                    outport.send(out_msg)
    except KeyboardInterrupt:
        print("\nStopped. Sending All Notes Off...")
        with mido.open_output(port_name) as outport:
            for ch in range(16):
                outport.send(mido.Message("control_change", channel=ch, control=123, value=0))
                outport.send(mido.Message("control_change", channel=ch, control=120, value=0))


if __name__ == "__main__":
    main()
