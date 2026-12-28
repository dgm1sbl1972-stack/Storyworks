// port
// (Portfolio filtering removed here — it already runs from the other JS file.
//  Keeping it in both files made every filter click run twice.)

// TEAMS
document.querySelectorAll('.view-profile-btn').forEach(btn => {
  btn.addEventListener('click', function (e) {
    e.stopPropagation();
    const member = this.closest('.team-member');
    const nameEl = member ? member.querySelector('.member-name') : null;
    const memberName = nameEl ? nameEl.textContent : '';
    console.log('View profile for:', memberName);
    // Add your profile viewing logic here
    alert('Opening profile for ' + memberName);
  });
});

document.querySelectorAll('.social-link').forEach(link => {
  link.addEventListener('click', function (e) {
    e.preventDefault();
    e.stopPropagation();
    console.log('Social link clicked');
    // Add your social link logic here
  });
});

// Clients (only runs on pages that have the logo section)
(function () {
  const logoSection = document.getElementById('logoSection');
  const logoHeader = document.getElementById('logoHeader');
  if (!logoSection || !logoHeader || !('IntersectionObserver' in window)) return;
  new IntersectionObserver((entries, obs) => {
    if (entries[0].isIntersecting) {
      logoHeader.classList.add('on');
      obs.disconnect();
    }
  }, { threshold: 0.15 }).observe(logoSection);
})();