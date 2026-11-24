#!/usr/bin/perl
my $project_dir			= $ARGV[0];
my $target_build_dir	= $ARGV[1];
my $build_type			= $ARGV[2];
my $use_jumbo_compile	= $ARGV[3];
my $archs = $ARGV[4];

my $root_folder			= $project_dir."/../../";
my $scripts_dir			= $project_dir."/scripts/";

# Xcode's build environment and clean Macs often have no bare "python" on PATH
# (only python3), so every Python step below runs through this interpreter.
my $python				= find_python();

print("project_dir: ".$project_dir."\n");
print("target_build_dir: ".$target_build_dir."\n");
print("build_type: ".$build_type."\n");
print("use_jumbo_compile: ".$use_jumbo_compile."\n");
print("archs: ".$archs."\n");

# The opera_autoupdate checker is not built or shipped on Mac: autoupdater.cpp
# compiles it out with _MACINTOSH_ and the app upgrades through Update.app
# (copied in by buildresources.pl). Building it here only produced an
# x86_64-only binary that nothing uses.

_runcommand("cd \"".$scripts_dir."\"; perl createdefaultfiles.pl \"".$project_dir."\"");
_runcommand("rm -rf \"".$target_build_dir."/Opera.app/Contents/Frameworks/Opera.framework/Versions/A/Headers\"");
_runcommand("rm -rf \"".$target_build_dir."/Opera.app/Contents/Frameworks/Opera.framework/Headers\"");

_runcommand("mkdir -p \"".$target_build_dir."/Opera.app/Contents/Frameworks/Opera.framework/Versions/A/Headers\"");

_runcommand("ln -fs \"Versions/A/Headers\" \"".$target_build_dir."/Opera.app/Contents/Frameworks/Opera.framework/Headers\"");

_runcommand("cp -f \"".$project_dir."/embrowser/EmBrowserInit.h\" \"".$target_build_dir."/Opera.app/Contents/Frameworks/Opera.framework/Versions/A/Headers/\"");

my $cmd = "cd \"".$target_build_dir."\"; \"".$python."\" -W ignore \"".$root_folder."modules/hardcore/scripts/operasetup.py\" -I\"".$root_folder."\" --platform_product_config=\"platforms/mac/product_config.h\" -D_MACINTOSH_";
if ($build_type =~ m/^debug$/i)
{
	$cmd .= " -D_DEBUG -DFEATURE_SELFTEST=YES";
}
else
{
	$cmd = $cmd." -DFEATURE_SELFTEST=NO";
}
$cmd = $cmd." --mainline_configuration=current --platform_product_config=platforms/mac/product_config.h -I\"".$root_folder."\" --generate_pch";
my $status = _runcommand($cmd);
if (!$status) {
	exit 1;
}

$status = _runcommand("\"".$python."\" \"".$root_folder."adjunct/desktop_util/search/generate_hardcoded_searches.py\"");
if (!$status) {
	exit 1;
}

$status = _runcommand("\"".$python."\" \"".$scripts_dir."buildproject.py\" \"".$root_folder."\" \"".$scripts_dir."project-skeleton.txt\" ".$use_jumbo_compile);
if (!$status) {
	exit 1;
}

# Returns the first python3 (or python) found on PATH or in the usual
# Homebrew/system locations. Dies if none exists so the build fails loudly.
sub find_python
{
	my @dirs = (split(/:/, $ENV{'PATH'} || ''), '/opt/homebrew/bin', '/usr/local/bin', '/usr/bin');
	foreach my $name ('python3', 'python')
	{
		foreach my $dir (@dirs)
		{
			next if $dir eq '';
			return $dir."/".$name if -x $dir."/".$name;
		}
	}
	die("No python interpreter found (install python3)\n");
}

sub _runcommand
{
	my $cmd = shift;	# Command to run
	if (defined($cmd) && $cmd ne "")
	{
#	      print("\$cmd: ".$cmd."\n");
 
		# Run the command
		my @output = `$cmd`;
#	      print(@output."\n");
 
		# Get the return of the command run
		my $return_code = ($? >> 8);
		
		# Swap the return code to a true false scheme 
		# because I really don't care about the error itself
		if ($return_code == 0)
		{
			return 1; #(1, @output);
		}
	}
	
	return 0; #(0, "");
}
