module.exports = {
  apps : [{
    name   : "groupbot",
    script : "./main.py",
    interpreter: "python",
    autorestart: true,
    watch: false,
    max_memory_restart: '1G',
    env: {
      NODE_ENV: "development",
      DB_NAME: "moderator_bot.db",
    },
  }]
};
