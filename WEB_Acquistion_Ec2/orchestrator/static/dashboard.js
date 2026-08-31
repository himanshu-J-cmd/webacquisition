class DashboardMonitor {
    constructor() {
        this.ws = null;
        this.reconnectAttempts = 0;
        this.maxReconnectAttempts = 5;
        this.reconnectDelay = 1000; // Start with 1 second
        this.metrics = null;
        this.updateInterval = null;

        this.init();
    }

    init() {
        this.connect();
    }

    connect() {
        const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const url = `${protocol}//${window.location.host}/api/monitor/ws`;

        this.ws = new WebSocket(url);

        this.ws.onopen = () => {
            console.log('Connected to monitoring WebSocket');
            this.reconnectAttempts = 0;
            this.reconnectDelay = 1000;
            this.setConnectionStatus(true);
        };

        this.ws.onmessage = (event) => {
            try {
                this.metrics = JSON.parse(event.data);
                this.updateDashboard();
            } catch (e) {
                console.error('Failed to parse metrics:', e);
            }
        };

        this.ws.onerror = (error) => {
            console.error('WebSocket error:', error);
            this.setConnectionStatus(false);
        };

        this.ws.onclose = () => {
            console.log('WebSocket connection closed');
            this.setConnectionStatus(false);
            this.attemptReconnect();
        };
    }

    attemptReconnect() {
        if (this.reconnectAttempts < this.maxReconnectAttempts) {
            this.reconnectAttempts++;
            console.log(`Attempting to reconnect (${this.reconnectAttempts}/${this.maxReconnectAttempts})...`);

            setTimeout(() => {
                this.connect();
            }, this.reconnectDelay);

            this.reconnectDelay = Math.min(this.reconnectDelay * 2, 30000); // Exponential backoff, max 30s
        } else {
            console.error('Max reconnection attempts reached');
        }
    }

    setConnectionStatus(connected) {
        const element = document.getElementById('connectionStatus');
        if (connected) {
            element.classList.add('connected');
            element.classList.remove('disconnected');
            element.innerHTML = '<div class="dot"></div><span>Connected</span>';
        } else {
            element.classList.add('disconnected');
            element.classList.remove('connected');
            element.innerHTML = '<div class="dot"></div><span>Disconnected</span>';
        }
    }

    updateDashboard() {
        if (!this.metrics) return;

        const m = this.metrics;
        const now = new Date();

        // Update timestamp
        document.getElementById('lastUpdate').textContent = `Last update: ${now.toLocaleTimeString()}`;

        // Update metric cards
        document.getElementById('pagesFetched').textContent = m.pages_fetched;
        document.getElementById('pagesFailed').textContent = m.pages_failed;
        document.getElementById('throughput').textContent = m.throughput_pages_per_min.toFixed(1);

        const cacheHitRate = (m.cache_hit_rate * 100).toFixed(1);
        document.getElementById('cacheHitRate').textContent = cacheHitRate + '%';
        document.getElementById('cacheHits').textContent = `${m.cache_hits} hits`;

        document.getElementById('cpuPercent').textContent = m.cpu_percent.toFixed(1) + '%';
        document.getElementById('cpuBar').style.width = Math.min(m.cpu_percent, 100) + '%';

        document.getElementById('memoryPercent').textContent = m.memory_percent.toFixed(1) + '%';
        document.getElementById('memoryBar').style.width = Math.min(m.memory_percent, 100) + '%';

        // Update status indicator
        const statusIndicator = document.getElementById('statusIndicator');
        if (m.memory_percent > 80 || m.cpu_percent > 80) {
            statusIndicator.className = 'status-indicator warning';
        } else if (m.memory_percent > 90 || m.cpu_percent > 90) {
            statusIndicator.className = 'status-indicator error';
        } else {
            statusIndicator.className = 'status-indicator healthy';
        }

        // Update browser pool
        this.updateBrowserPool(m.browser_pool);

        // Update errors
        this.updateErrorsList(m.recent_errors);
    }

    updateBrowserPool(poolMetrics) {
        const available = poolMetrics.available || 0;
        const inUse = poolMetrics.in_use || 0;
        const capacity = poolMetrics.capacity || 25;

        // Update visual representation
        const visual = document.getElementById('browserPoolVisual');
        visual.innerHTML = '';

        for (let i = 0; i < capacity; i++) {
            const browser = document.createElement('div');
            browser.className = i < inUse ? 'browser active' : 'browser idle';
            browser.title = i < inUse ? 'In use' : 'Available';
            browser.textContent = i + 1;
            visual.appendChild(browser);
        }

        // Update stats
        document.getElementById('poolStats').textContent = `${inUse} active, ${available} available`;

        // Show warning if high utilization
        const warning = document.getElementById('poolWarning');
        const utilization = poolMetrics.utilization_percent || 0;
        if (utilization > 80) {
            warning.style.display = 'block';
        } else {
            warning.style.display = 'none';
        }
    }

    updateErrorsList(errors) {
        const errorsList = document.getElementById('errorsList');

        if (!errors || errors.length === 0) {
            errorsList.innerHTML = '<div class="no-errors">No errors in this session</div>';
            return;
        }

        errorsList.innerHTML = errors.map(error => `
            <div class="error-item">
                <strong>${error.type.toUpperCase()}</strong><br>
                <div class="url" title="${error.url}">URL: ${error.url}</div>
                <div>${error.error}</div>
                <div class="timestamp">${new Date(error.timestamp).toLocaleTimeString()}</div>
            </div>
        `).join('');
    }

    close() {
        if (this.ws) {
            this.ws.close();
        }
        if (this.updateInterval) {
            clearInterval(this.updateInterval);
        }
    }
}

// Initialize dashboard when DOM is ready
document.addEventListener('DOMContentLoaded', () => {
    window.dashboard = new DashboardMonitor();
});

// Cleanup on page unload
window.addEventListener('beforeunload', () => {
    if (window.dashboard) {
        window.dashboard.close();
    }
});
