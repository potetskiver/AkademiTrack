// AkademiTrack notification helper (macOS).
//
// Usage: AkademiTrackNotifier <title> <message>
//
// macOS only delivers UserNotifications from a process inside an app bundle with
// its own bundle identifier, so the .NET app launches this tiny bundled helper
// (Helpers/AkademiTrackNotifier.app) to show a notification with the
// AkademiTrack name and icon.
//
// Exit codes: 0 delivered, 1 usage, 2 permission denied, 3 error or timeout.
// No network or file access.

#import <AppKit/AppKit.h>
#import <UserNotifications/UserNotifications.h>

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        // Accessory: no Dock icon and no menu bar while the helper runs.
        [[NSApplication sharedApplication] setActivationPolicy:NSApplicationActivationPolicyAccessory];

        if (argc < 3) {
            fprintf(stderr, "Usage: AkademiTrackNotifier <title> <message>\n");
            return 1;
        }

        UNMutableNotificationContent *content = [UNMutableNotificationContent new];
        content.title = [NSString stringWithUTF8String:argv[1]] ?: @"";
        content.body = [NSString stringWithUTF8String:argv[2]] ?: @"";
        content.sound = [UNNotificationSound defaultSound];

        UNNotificationRequest *request =
            [UNNotificationRequest requestWithIdentifier:[NSUUID UUID].UUIDString
                                                 content:content
                                                 trigger:nil]; // nil = deliver now

        UNUserNotificationCenter *center = [UNUserNotificationCenter currentNotificationCenter];
        dispatch_semaphore_t done = dispatch_semaphore_create(0);
        __block int exitCode = 3;

        [center requestAuthorizationWithOptions:(UNAuthorizationOptionAlert | UNAuthorizationOptionSound)
                              completionHandler:^(BOOL granted, NSError *authError) {
            if (!granted) {
                fprintf(stderr, "Permission denied%s%s\n",
                        authError ? ": " : "",
                        authError ? authError.localizedDescription.UTF8String : "");
                exitCode = 2;
                dispatch_semaphore_signal(done);
                return;
            }

            [center addNotificationRequest:request withCompletionHandler:^(NSError *addError) {
                if (addError) {
                    fprintf(stderr, "Notification error: %s\n", addError.localizedDescription.UTF8String);
                    exitCode = 3;
                } else {
                    exitCode = 0;
                }
                dispatch_semaphore_signal(done);
            }];
        }];

        // The first run shows the "allow notifications" prompt, so allow some time.
        if (dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW, 10 * NSEC_PER_SEC)) != 0) {
            fprintf(stderr, "Timed out waiting for the notification center\n");
            return 3;
        }

        // Give the notification center a moment to take the request before exiting.
        [NSThread sleepForTimeInterval:0.3];
        return exitCode;
    }
}
