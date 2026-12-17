document.addEventListener('DOMContentLoaded', () => {
  const deck = document.getElementById('CardDeck');
  const toggle = document.getElementById('CardToggle');
  if (!deck || !toggle) return;
  toggle.addEventListener('click', () => {
    deck.dataset.front = deck.dataset.front === 'apple' ? 'google' : 'apple';
  });
});
