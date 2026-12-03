import {defineConfig} from '@playwright/test';
import {existsSync} from 'node:fs';
const python = process.env.CAMPAIGN_TEST_PYTHON ?? (existsSync('../../.local/hosted-venv/bin/python') ? '../../.local/hosted-venv/bin/python' : '../../.venv/bin/python');
export default defineConfig({testDir:'tests/browser', workers:1, timeout:30000,
  use:{baseURL:'http://127.0.0.1:18769', trace:'retain-on-failure'},
  projects:[{name:'desktop',use:{browserName:'chromium',viewport:{width:1440,height:1000}}},
    {name:'narrow',use:{browserName:'chromium',viewport:{width:390,height:844}}}],
  webServer:{command:`${python} -B ../../tests/support/review_browser_server.py 18769`,url:'http://127.0.0.1:18769/__test/ready',reuseExistingServer:false},
});
