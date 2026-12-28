document.addEventListener('DOMContentLoaded', () => {
    const dateStart = document.getElementById('date-start');
    const dateEnd = document.getElementById('date-end');
    if (dateStart) dateStart.onchange = (e) => { if(typeof filters !== 'undefined') { filters.DateStart = e.target.value; if(typeof applyFilters === 'function') applyFilters(); } };
    if (dateEnd) dateEnd.onchange = (e) => { if(typeof filters !== 'undefined') { filters.DateEnd = e.target.value; if(typeof applyFilters === 'function') applyFilters(); } };
    if (typeof filters !== 'undefined') {
        if (dateStart && filters.DateStart) dateStart.value = filters.DateStart;
        if (dateEnd && filters.DateEnd) dateEnd.value = filters.DateEnd;
    }


    // Global Sidebar toggle
    const toggleBtnSidebar = document.getElementById('sidebar-toggle');
    const sidebar = document.querySelector('.sidebar');
    if (toggleBtnSidebar && sidebar) {
        // Prevent multiple bindings if theme.js runs multiple times or something
        if (!window.sidebarToggleBound) {
            toggleBtnSidebar.addEventListener('click', () => {
                sidebar.classList.toggle('collapsed');
                localStorage.setItem('sidebar-collapsed', sidebar.classList.contains('collapsed'));
            });
            window.sidebarToggleBound = true;
        }
        if (localStorage.getItem('sidebar-collapsed') === 'true') {
            sidebar.classList.add('collapsed');
        }
    }

    // Global Dropdown Header click listener
    document.addEventListener('click', (e) => {
        const header = e.target.closest('.dropdown-header');
        if (header) {
            const dropdown = header.closest('.dropdown');
            if (dropdown) {
                const content = dropdown.querySelector('.dropdown-content');
                if (content) content.classList.toggle('show');
            }
        }
    });

    const html = document.documentElement;
    const themeBtn = document.getElementById('theme-toggle');
    
    const savedTheme = localStorage.getItem('theme') || 'light';
    html.setAttribute('data-theme', savedTheme);
    updateToggleIcon(savedTheme);
    
    if (themeBtn) {
        themeBtn.addEventListener('click', () => {
            const currentTheme = html.getAttribute('data-theme');
            const newTheme = currentTheme === 'dark' ? 'light' : 'dark';
            
            html.setAttribute('data-theme', newTheme);
            localStorage.setItem('theme', newTheme);
            updateToggleIcon(newTheme);
        });
    }
    
    function updateToggleIcon(theme) {
        if (!themeBtn) return;
        themeBtn.innerHTML = theme === 'dark' ? '🌙' : '☀️';
        themeBtn.title = `Switch to ${theme === 'dark' ? 'Light' : 'Dark'} Mode`;
    }

    // Optional user session check (no forced redirect for open dashboard)
    fetch('/api/user_info', { credentials: 'same-origin', cache: 'no-store' })
        .then(res => res.json())
        .then(data => {
            if (data && data.authenticated) {
                window.currentUser = data;
                injectUserProfile(data);
            }
        })
        .catch(err => {
            // Quietly ignore if auth endpoint is not configured
        });


    function injectUserProfile(userData) {
        const headerRight = document.querySelector('.header-right');
        const themeToggle = document.getElementById('theme-toggle');
        
        if (!headerRight || !themeToggle) return;

        // Prevent duplicate elements: base.html template already renders user-profile-menu and refresh-db-btn
        if (headerRight.querySelector('.user-profile-menu') || document.getElementById('avatar-toggle-btn')) {
            return;
        }
        
        // Inject spinning keyframes style once
        if (!document.getElementById('refresh-db-spin-style')) {
            const style = document.createElement('style');
            style.id = 'refresh-db-spin-style';
            style.innerHTML = `
                @keyframes spin {
                    0% { transform: rotate(0deg); }
                    100% { transform: rotate(360deg); }
                }
                .spinning {
                    animation: spin 1.5s linear infinite;
                }
            `;
            document.head.appendChild(style);
        }

        function showToast(message, type = 'info') {
            let container = document.getElementById('toast-container');
            if (!container) {
                container = document.createElement('div');
                container.id = 'toast-container';
                container.style.position = 'fixed';
                container.style.bottom = '20px';
                container.style.right = '20px';
                container.style.zIndex = '9999';
                container.style.display = 'flex';
                container.style.flexDirection = 'column';
                container.style.gap = '10px';
                document.body.appendChild(container);
            }
            
            const toast = document.createElement('div');
            toast.className = `toast toast-${type}`;
            toast.style.background = 'rgba(30, 30, 40, 0.85)';
            toast.style.backdropFilter = 'blur(10px)';
            toast.style.webkitBackdropFilter = 'blur(10px)';
            toast.style.border = '1px solid rgba(255, 255, 255, 0.1)';
            toast.style.borderRadius = '8px';
            toast.style.padding = '12px 20px';
            toast.style.color = '#fff';
            toast.style.fontFamily = "'Outfit', sans-serif";
            toast.style.fontSize = '14px';
            toast.style.boxShadow = '0 8px 32px 0 rgba(0, 0, 0, 0.37)';
            toast.style.opacity = '0';
            toast.style.transform = 'translateY(20px)';
            toast.style.transition = 'all 0.3s cubic-bezier(0.68, -0.55, 0.265, 1.55)';
            
            let icon = 'ℹ️';
            if (type === 'success') {
                icon = '✅';
                toast.style.borderLeft = '4px solid #28a745';
            } else if (type === 'error') {
                icon = '❌';
                toast.style.borderLeft = '4px solid #dc3545';
            } else if (type === 'info') {
                icon = '🔄';
                toast.style.borderLeft = '4px solid #17a2b8';
            }
            
            toast.innerHTML = `<span style="margin-right: 8px;">${icon}</span>${message}`;
            container.appendChild(toast);
            
            setTimeout(() => {
                toast.style.opacity = '1';
                toast.style.transform = 'translateY(0)';
            }, 10);
            
            setTimeout(() => {
                toast.style.opacity = '0';
                toast.style.transform = 'translateY(-20px)';
                setTimeout(() => {
                    toast.remove();
                }, 300);
            }, 4000);
        }

        // Inject Refresh DB Button if not already present
        let refreshBtn = document.getElementById('refresh-db-btn');
        if (!refreshBtn) {
            refreshBtn = document.createElement('button');
            refreshBtn.id = 'refresh-db-btn';
            refreshBtn.className = 'header-btn';
            refreshBtn.title = 'Refresh Database';
            refreshBtn.style.background = 'none';
            refreshBtn.style.border = 'none';
            refreshBtn.style.color = 'white';
            refreshBtn.style.fontSize = '20px';
            refreshBtn.style.cursor = 'pointer';
            refreshBtn.style.marginRight = '10px';
            refreshBtn.style.transition = 'transform 0.3s ease';
            refreshBtn.innerHTML = '🔄';
            headerRight.insertBefore(refreshBtn, themeToggle);
        }
        
        refreshBtn.addEventListener('click', async () => {
            if (refreshBtn.classList.contains('spinning')) return;
            refreshBtn.classList.add('spinning');
            refreshBtn.style.pointerEvents = 'none';
            showToast('Starting database synchronization...', 'info');
            
            try {
                const response = await fetch('/api/refresh_db', { method: 'POST', credentials: 'same-origin', cache: 'no-store' });
                const result = await response.json();
                if (response.ok && result.status === 'success') {
                    showToast(result.message, 'success');
                    setTimeout(() => {
                        window.location.reload();
                    }, 2000);
                } else {
                    showToast(result.message || 'Refresh failed', 'error');
                    refreshBtn.classList.remove('spinning');
                    refreshBtn.style.pointerEvents = 'auto';
                }
            } catch (err) {
                console.error(err);
                showToast('Connection error occurred during database refresh.', 'error');
                refreshBtn.classList.remove('spinning');
                refreshBtn.style.pointerEvents = 'auto';
            }
        });

        // Create Dropdown Container
        const profileMenu = document.createElement('div');
        profileMenu.className = 'user-profile-menu';
        profileMenu.style.marginRight = '5px';
        
        // Initial letter for Avatar
        const initial = userData.display_name ? userData.display_name.charAt(0).toUpperCase() : (userData.username ? userData.username.charAt(0).toUpperCase() : 'U');
        const firstName = userData.display_name ? userData.display_name.split(' ')[0] : (userData.username ? userData.username : 'User');
        
        profileMenu.innerHTML = `
            <button class="avatar-btn" id="avatar-toggle-btn" title="View Profile" style="outline: none; display: flex; align-items: center; gap: 10px;">
                <span style="font-size: 15px; font-weight: 500; font-family: 'Outfit', sans-serif; white-space: nowrap; color: white;">Hi, ${firstName}</span>
                <div class="avatar-circle">${initial}</div>
                <span style="color: white; font-size: 10px; margin-left: -5px;">&#x25BC;</span>
            </button>
            <div class="user-dropdown-content" id="user-dropdown">
                <div class="user-info-header">
                    <span class="user-display-name">${userData.display_name || userData.username}</span>
                    <span class="user-email">${userData.email || (userData.username + '@jabil.com')}</span>
                </div>
                <div class="user-dropdown-divider"></div>
                <button class="logout-btn" id="logout-submit-btn">
                    <span>🚪</span> Log Out
                </button>
            </div>
        `;
        
        // Prepend before the theme toggle
        headerRight.insertBefore(profileMenu, themeToggle);
        
        const avatarBtn = profileMenu.querySelector('#avatar-toggle-btn');
        const dropdown = profileMenu.querySelector('#user-dropdown');
        const logoutBtn = profileMenu.querySelector('#logout-submit-btn');
        
        // Toggle Dropdown
        avatarBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            dropdown.classList.toggle('show');
        });
        
        // Close Dropdown when clicking outside
        document.addEventListener('click', () => {
            dropdown.classList.remove('show');
        });
        
        dropdown.addEventListener('click', (e) => {
            e.stopPropagation();
        });
        
        // Handle Logout Action
        logoutBtn.addEventListener('click', async () => {
            try {
                const response = await fetch('/api/logout', { method: 'POST', credentials: 'same-origin', cache: 'no-store' });
                if (response.ok) {
                    const currentPage = window.location.pathname.split('/').pop() || 'home.html';
                    window.location.href = `login.html?redirect=${encodeURIComponent(currentPage)}`;
                } else {
                    alert('Logout failed. Please try again.');
                }
            } catch (err) {
                console.error(err);
                alert('Connection error occurred during logout.');
            }
        });
    }

    // ── Active Nav Highlighting ──────────────────────────────────────────
    // Auto-detect current page and highlight the matching header-link
    const dataPages = ['ai_vision_defect', 'machine_defect', 'next_action', 'ai_coverage'];
    const pagePath = window.location.pathname;
    const pageName = pagePath.substring(pagePath.lastIndexOf('/') + 1).replace(/\.html$/, '');

    // Mark direct nav links active
    document.querySelectorAll('.header-nav > .header-link').forEach(link => {
        const href = link.getAttribute('href') || '';
        const linkPage = href.replace(/\.html$/, '');
        if (linkPage && linkPage !== '#' && (pageName === linkPage || pagePath.endsWith('/' + linkPage))) {
            link.classList.add('active');
        }
    });

    // Mark "Data Pages" dropdown active when on a sub-page
    const dropdown = document.querySelector('.header-dropdown');
    if (dropdown && dataPages.includes(pageName)) {
        dropdown.classList.add('active');
        // Also highlight the specific sub-link inside the dropdown
        dropdown.querySelectorAll('.header-dropdown-content a').forEach(link => {
            const href = link.getAttribute('href') || '';
            const linkPage = href.replace(/\.html$/, '');
            if (linkPage === pageName) {
                link.classList.add('active');
            }
        });
    }
});
