const http = require('http');

http.get('http://localhost:5055/api/home/data', (res) => {
    let data = '';
    res.on('data', chunk => data += chunk);
    res.on('end', () => {
        try {
            const json = JSON.parse(data);
            const b1OrdersList = json.block1.sample_orders;
            console.log('Successfully fetched sample_orders:', b1OrdersList.length);
            
            // Test filter with plant = 'Plant 1', bay = 'BAY 6'
            const currentGlobalFilters = { plant: 'Plant 1', bay: 'BAY 6' };
            function matchesFilter(val, filterVal) {
                if (!filterVal) return true;
                if (!val || val === '-') return false;
                const sVal = String(val).toLowerCase().replace('bay', '').replace(' ', '');
                const sFilt = String(filterVal).toLowerCase().replace('bay', '').replace(' ', '');
                return sVal.includes(sFilt) || sFilt.includes(sVal);
            }
            
            const filtered = b1OrdersList.filter(o => {
                if (currentGlobalFilters.plant && !matchesFilter(o.plant, currentGlobalFilters.plant)) return false;
                if (currentGlobalFilters.bay && !matchesFilter(o.bay, currentGlobalFilters.bay)) return false;
                return true;
            });
            console.log('Filtered orders count for Bay 6:', filtered.length);
            
            const models = new Set();
            const trained = new Set();
            filtered.forEach(r => {
                const m = r.model || 'unknown';
                models.add(m);
                if (r.training_status === 'Trained') trained.add(m);
            });
            console.log(`Models: ${trained.size} / ${models.size}`);
        } catch (e) {
            console.error('Error:', e);
        }
    });
}).on('error', err => console.error(err));

