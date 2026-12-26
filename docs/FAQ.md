# FAQ

## Can callers keep using the current business number?

Yes. The iPhone keeps the existing SIM. Callers dial the same mobile number they already have.

## Does Gotchu need a virtual number, porting, or call forwarding?

This prototype uses the phone’s own SIM and number. The Mac answers through Apple Continuity.

## Why BlackHole 2ch and BlackHole 16ch?

One device captures the caller. The other plays the AI voice into the call microphone. Separate devices prevent the AI from hearing itself.

## Why not use the MacBook microphone and speakers?

Room audio adds echo, noise, and privacy risk. Gotchu requires the named BlackHole devices and refuses a silent fallback.

## Does it work in India with Jio or Airtel?

The prototype was built for an existing Indian SIM. The iPhone handles the carrier call. Carrier terms still apply.

## Does it work with WhatsApp?

Yes. WhatsApp Web is a second path. The browser carries the call. BlackHole carries the audio. Answer and hang-up stay manual.

## Which AI model does it use?

The live call path uses Gemini Live. The Mac app can store an OpenAI key for the later Realtime path.

## Which languages are supported?

English is the tested path. Hindi, Hinglish, and Marathi are product goals and need live call testing before they are claimed.

## Can it cold-call a list?

No. The prototype is one consenting call at a time. Bulk dialling is out of scope.

## Is recording on?

No. A mixed WAV is written only when recording and caller consent are both set.

## Is this production software?

It is a working prototype with live-call evidence. It is not a hosted call-centre product.

## Where do business facts live?

`config/business.md`, or the Business screen in the Gotchu Mac app. The agent must not invent missing facts.
