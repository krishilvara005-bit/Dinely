// ---------------------------------------------------------------------------
// Policies page — tab switching between Privacy Policy, Terms & Conditions,
// Refund Policy, and FAQ. Supports deep-linking, e.g. policies.html#refund
// (used by the footer links on every other page).
// ---------------------------------------------------------------------------

document.addEventListener('DOMContentLoaded', () => {
    const tabs = document.querySelectorAll('.policy-tab');
    const panels = document.querySelectorAll('.policy-panel');
    const validTabs = Array.from(tabs).map(t => t.dataset.tab);

    function activateTab(tabName, { scroll = false } = {}) {
        if (!validTabs.includes(tabName)) return;

        tabs.forEach(tab => {
            tab.classList.toggle('active', tab.dataset.tab === tabName);
        });
        panels.forEach(panel => {
            panel.classList.toggle('active', panel.id === tabName);
        });

        if (scroll) {
            const content = document.querySelector('.policies-content');
            if (content) content.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
    }

    tabs.forEach(tab => {
        tab.addEventListener('click', (e) => {
            e.preventDefault();
            const tabName = tab.dataset.tab;
            history.replaceState(null, '', `#${tabName}`);
            activateTab(tabName, { scroll: true });
        });
    });

    // Open the right tab based on the URL hash on load (or fall back to Privacy Policy).
    const initialTab = (window.location.hash || '').replace('#', '');
    activateTab(validTabs.includes(initialTab) ? initialTab : 'privacy');

    // Support back/forward navigation and direct hash changes.
    window.addEventListener('hashchange', () => {
        const tabName = (window.location.hash || '').replace('#', '');
        if (validTabs.includes(tabName)) activateTab(tabName, { scroll: true });
    });
});
