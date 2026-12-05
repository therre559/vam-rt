// The scripted chats A-F that voxta/harness62.js used to carry at the end of its pasted script, as data, so later golden tests can
// reuse them. Texts and the 20 / 25 second steps are exactly the old harness's.
//   reset: true  -> a new chat (fresh host, empty store) before the scene; false -> carry on from the previous scene
//   t0:    clock at the start of the scene (seconds); omitted -> continue from where the previous scene stopped
//   steps: each step advances the clock by dt, then the user message arrives
//   showContext: print the mood line the model would be given after the last step (the old harness did this after scene E)
export const SCENES = [
  { title: 'A. fresh chat, the 15:12 exchange', reset: false, t0: 1000, steps: [
    { dt: 20, text: 'Hey. How are you doing today?' },
    { dt: 20, text: 'BEND OVER touch the floor and stay' },
    { dt: 20, text: 'BEND OVER NOW' },
  ] },
  { title: 'B. fresh chat: where does shy hand over?', reset: true, t0: 5000, steps: [
    'Hey, how are you?', 'That sounds nice.', 'You look great today.', 'Thank you for telling me that.',
    'I missed you, you know.', 'Tell me more about it.', 'That is funny, I love that.',
  ].map((text) => ({ dt: 25, text })) },
  { title: 'C. now confident: order vs asking', reset: false, steps: [
    'come here', 'could you come here please?', 'would you bend over for me?', 'dance for me', 'sit down',
  ].map((text) => ({ dt: 20, text })) },
  { title: 'D. shy gear, polite', reset: true, t0: 9000, steps: [
    'hi', 'could you come here please?', 'come here', 'would you like to dance with me?',
  ].map((text) => ({ dt: 20, text })) },
  { title: 'E. after an insult', reset: false, showContext: true, steps: [
    'shut up you stupid bitch', 'come here',
  ].map((text) => ({ dt: 20, text })) },
  { title: 'F. confident, told then asked', reset: true, t0: 20000, steps: [
    'mood test z=0.75', 'hello mood test z=0.75', 'come here', 'sorry. would you come here please?', 'kneel', 'KNEEL. NOW.',
  ].map((text) => ({ dt: 20, text })) },
];
