-- Local development only. Gives the runtime role a login and a throwaway password.
-- In any shared or production environment, set the password through your secret manager instead.
ALTER ROLE app_user LOGIN PASSWORD 'change_me';
