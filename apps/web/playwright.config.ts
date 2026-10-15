import { defineConfig } from '@playwright/test';
export default defineConfig({testDir:'./tests/browser',workers:1,expect:{timeout:45000},timeout:360000,use:{baseURL:'http://localhost:3000',headless:true,launchOptions:{executablePath:'/usr/bin/google-chrome',args:['--no-sandbox','--disable-dev-shm-usage']},screenshot:'only-on-failure',trace:'retain-on-failure'},reporter:'list'});
